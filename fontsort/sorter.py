"""Plan and carry out sorting a folder full of font files.

The job, in order: find the font files, read what each one calls itself,
work out where it belongs, spot exact duplicates, then move things —
or just print the plan when ``--dry-run`` is on.

Nothing is ever deleted by default. Duplicates are set aside in a
``Duplicates`` folder, unreadable files are left where they are (or moved
to ``_unreadable`` with ``--quarantine``), and a target filename that is
already taken gets a `` (2)`` suffix instead of overwriting anything.
``--force`` is the only way an existing file gets replaced, and ``--backup``
keeps a ``.bak`` copy of it first.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .fontinfo import FontError, FontInfo, read_font_file

FONT_EXTENSIONS = {".ttf", ".otf", ".ttc"}
DUPLICATES_DIR = "Duplicates"
UNREADABLE_DIR = "_unreadable"

# Folders I create myself — never re-scan them on a later run, or a second
# run would try to sort its own output.
OWN_OUTPUT_DIRS = {DUPLICATES_DIR, UNREADABLE_DIR}

# Characters that have no business in a filename on Windows or macOS.
_UNSAFE_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def slugify(text: str) -> str:
    """Make a string safe for use as a file or folder name.

    Keeps letters, digits, spaces, hyphens, dots and underscores; anything
    else becomes a space, runs of spaces collapse, and a name that ends up
    empty becomes "Unknown". A font family called ``A/B Test`` would
    otherwise try to create a subfolder — that is the bug this prevents.
    """
    cleaned = _UNSAFE_CHARS.sub(" ", text).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned or "Unknown"


@dataclass
class PlannedMove:
    """One file, its destination, and why it is going there."""

    source: Path
    target: Path
    family: str
    style: str
    reason: str  # "sorted", "duplicate", "unreadable", "already-sorted"


@dataclass
class SortReport:
    """Everything that happened (or would happen, on a dry run)."""

    folder: Path
    dry_run: bool
    moved: list[PlannedMove] = field(default_factory=list)
    already_sorted: list[Path] = field(default_factory=list)
    duplicates: list[PlannedMove] = field(default_factory=list)
    unreadable: list[tuple[Path, str]] = field(default_factory=list)
    skipped_non_fonts: int = 0
    deleted_duplicates: list[Path] = field(default_factory=list)

    @property
    def total_fonts(self) -> int:
        return (
            len(self.moved)
            + len(self.already_sorted)
            + len(self.duplicates)
            + len(self.unreadable)
        )

    def to_dict(self) -> dict:
        """Machine-readable form for ``--format json``."""
        return {
            "folder": str(self.folder),
            "dry_run": self.dry_run,
            "total_fonts": self.total_fonts,
            "moved": [
                {"source": str(m.source), "target": str(m.target),
                 "family": m.family, "style": m.style}
                for m in self.moved
            ],
            "already_sorted": [str(p) for p in self.already_sorted],
            "duplicates": [
                {"source": str(m.source), "target": str(m.target)}
                for m in self.duplicates
            ],
            "deleted_duplicates": [str(p) for p in self.deleted_duplicates],
            "unreadable": [
                {"path": str(p), "reason": reason} for p, reason in self.unreadable
            ],
            "skipped_non_fonts": self.skipped_non_fonts,
        }

    def to_text(self) -> str:
        """Plain-English summary, written the way I would say it to someone."""
        verb = "Would move" if self.dry_run else "Moved"
        lines = [f"Sorted {self.folder}:"]
        sorted_moves = [m for m in self.moved if m.reason == "sorted"]
        families = sorted({m.family for m in sorted_moves})
        if sorted_moves:
            lines.append(
                f"  {verb} {len(sorted_moves)} font{'s' if len(sorted_moves) != 1 else ''} "
                f"into {len(families)} famil{'y' if len(families) == 1 else 'ies'}: "
                + ", ".join(families)
                + "."
            )
        quarantined = [m for m in self.moved if m.reason == "unreadable"]
        if quarantined:
            lines.append(
                f"  {verb} {len(quarantined)} unreadable file"
                f"{'s' if len(quarantined) != 1 else ''} into {UNREADABLE_DIR}/."
            )
        if self.already_sorted:
            lines.append(
                f"  {len(self.already_sorted)} already where "
                f"{'it belongs' if len(self.already_sorted) == 1 else 'they belong'} — left alone."
            )
        if self.duplicates:
            lines.append(
                f"  {len(self.duplicates)} exact duplicate{'s' if len(self.duplicates) != 1 else ''} "
                f"set aside in {DUPLICATES_DIR}/."
            )
        if self.deleted_duplicates:
            lines.append(
                f"  Deleted {len(self.deleted_duplicates)} exact duplicate"
                f"{'s' if len(self.deleted_duplicates) != 1 else ''}."
            )
        if self.unreadable:
            lines.append(
                f"  Couldn't read {len(self.unreadable)} file"
                f"{'s' if len(self.unreadable) != 1 else ''} — left in place:"
            )
            for path, reason in self.unreadable:
                lines.append(f"    {path.name}: {reason}")
        if self.skipped_non_fonts:
            lines.append(
                f"  {self.skipped_non_fonts} non-font file"
                f"{'s' if self.skipped_non_fonts != 1 else ''} left untouched."
            )
        if not self.moved and not self.duplicates and not self.deleted_duplicates:
            lines.append("  Nothing left to move.")
        if self.dry_run:
            lines.append("  (Dry run — nothing was moved.)")
        return "\n".join(lines)


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _iter_font_files(folder: Path, recursive: bool) -> tuple[list[Path], int]:
    """Collect font files, skipping my own output folders.

    Returns (font files, count of non-font files seen). Files directly
    inside Duplicates/ or _unreadable/ are not re-scanned — those are
    results of a previous run, not input.
    """
    fonts: list[Path] = []
    skipped = 0
    if recursive:
        walker = os.walk(folder)
    else:
        walker = [(str(folder), [], sorted(p.name for p in folder.iterdir() if p.is_file()))]
    for dirpath, dirnames, filenames in walker:
        dirnames[:] = [d for d in dirnames if d not in OWN_OUTPUT_DIRS]
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.suffix.lower() in FONT_EXTENSIONS:
                fonts.append(path)
            else:
                skipped += 1
    return fonts, skipped


def _normalise_style(style: str) -> str:
    """Map the names fonts use for their regular weight to one word.

    Plenty of fonts call their regular weight "Book" (DejaVu does),
    "Roman" or "Normal". For a filename those all mean the same thing,
    so they collapse to "Regular" — and "Book Italic" becomes just
    "Italic". The scan output still shows the font's own word; only
    the filename is normalised.
    """
    words = style.split()
    if not words:
        return "Regular"
    if words[0].lower() in {"book", "normal", "roman", "plain", "regular"}:
        rest = words[1:]
        return " ".join(rest) if rest else "Regular"
    return style


def _target_name(info: FontInfo, extension: str) -> str:
    """The filename a font gets: Family-Style.ext, or Family.ext for Regular.

    A collection (.ttc) holding several fonts is named "Family Collection",
    since no single style describes it.
    """
    family = slugify(info.family)
    if info.kind == "TTC" and info.fonts_in_collection > 1:
        return f"{family} Collection{extension}"
    style = _normalise_style(info.style)
    if style.lower() != "regular":
        return f"{family}-{slugify(style)}{extension}"
    return f"{family}{extension}"


def _free_name(target: Path, taken: set[Path] | frozenset[Path] = frozenset()) -> Path:
    """Find a free filename next to ``target``: "Name (2).ext", "Name (3).ext" ...

    ``taken`` is the set of names already claimed by this run's plan —
    checking the disk alone is not enough, since nothing has been moved
    yet when the plan is built.
    """
    if target not in taken and not target.exists():
        return target
    stem, suffix = target.stem, target.suffix
    n = 2
    while True:
        candidate = target.with_name(f"{stem} ({n}){suffix}")
        if candidate not in taken and not candidate.exists():
            return candidate
        n += 1


def _move_file(source: Path, target: Path) -> None:
    """Move a file, creating its folder first. Same-filesystem rename, so atomic."""
    target.parent.mkdir(parents=True, exist_ok=True)
    os.replace(source, target)


def sort_folder(
    folder: Path,
    *,
    dry_run: bool = False,
    force: bool = False,
    backup: bool = False,
    delete_duplicates: bool = False,
    quarantine: bool = False,
    recursive: bool = False,
    group_by_family: bool = True,
) -> SortReport:
    """Sort every font in ``folder``. Returns a report of what was done.

    Raises FileNotFoundError / NotADirectoryError for a bad folder — the
    CLI turns those into a one-line message, not a traceback.
    """
    if not folder.exists():
        raise FileNotFoundError(f"no such folder: {folder}")
    if not folder.is_dir():
        raise NotADirectoryError(f"not a folder: {folder}")

    report = SortReport(folder=folder, dry_run=dry_run)
    font_files, report.skipped_non_fonts = _iter_font_files(folder, recursive)

    # Read every font first, so a corrupt file at the end of the list
    # cannot leave the first half sorted and the rest untouched.
    parsed: list[tuple[Path, FontInfo | None, str]] = []
    for path in font_files:
        try:
            parsed.append((path, read_font_file(str(path)), ""))
        except FontError as exc:
            parsed.append((path, None, str(exc)))
        except OSError as exc:
            parsed.append((path, None, f"could not read file: {exc.strerror or exc}"))

    # Exact duplicates: same bytes, different filename. Keep the first one
    # (sorted by name, so the choice is stable run to run).
    by_hash: dict[str, list[tuple[Path, FontInfo]]] = {}
    for path, info, _reason in parsed:
        if info is None:
            continue
        by_hash.setdefault(_sha256(path), []).append((path, info))
    duplicate_paths: set[Path] = set()
    for paths in by_hash.values():
        if len(paths) > 1:
            for path, _info in sorted(paths, key=lambda item: item[0].name)[1:]:
                duplicate_paths.add(path)

    claimed_targets: set[Path] = set()
    for path, info, reason in parsed:
        if info is None:
            report.unreadable.append((path, reason))
            if quarantine:
                target = _free_name(folder / UNREADABLE_DIR / path.name, claimed_targets)
                claimed_targets.add(target)
                report.moved.append(
                    PlannedMove(path, target, "", "", "unreadable")
                )
            continue
        if path in duplicate_paths:
            if delete_duplicates:
                report.deleted_duplicates.append(path)
            else:
                target = _free_name(folder / DUPLICATES_DIR / path.name, claimed_targets)
                claimed_targets.add(target)
                report.duplicates.append(
                    PlannedMove(path, target, info.family, info.style, "duplicate")
                )
            continue

        extension = path.suffix.lower()
        new_name = _target_name(info, extension)
        dest_dir = folder / slugify(info.family) if group_by_family else folder
        target = dest_dir / new_name
        if path.resolve() == target.resolve() or path == target:
            report.already_sorted.append(path)
            continue
        if target in claimed_targets or (target.exists() and not force):
            target = _free_name(target, claimed_targets)
        claimed_targets.add(target)
        report.moved.append(
            PlannedMove(path, target, info.family, info.style, "sorted")
        )

    if dry_run:
        return report

    for move in report.moved:
        if move.reason == "unreadable":
            _move_file(move.source, move.target)
            continue
        if move.target.exists() and force:
            if backup:
                backup_path = _free_name(move.target.with_suffix(move.target.suffix + ".bak"))
                shutil.copy2(move.target, backup_path)
            move.target.unlink()
        _move_file(move.source, move.target)
    for move in report.duplicates:
        _move_file(move.source, move.target)
    for path in report.deleted_duplicates:
        path.unlink()
    return report


def scan_folder(folder: Path, *, recursive: bool = False) -> list[tuple[Path, FontInfo | FontError]]:
    """List what each font in ``folder`` calls itself, without moving anything."""
    if not folder.exists():
        raise FileNotFoundError(f"no such folder: {folder}")
    if not folder.is_dir():
        raise NotADirectoryError(f"not a folder: {folder}")
    font_files, _skipped = _iter_font_files(folder, recursive)
    results: list[tuple[Path, FontInfo | FontError]] = []
    for path in font_files:
        try:
            results.append((path, read_font_file(str(path))))
        except FontError as exc:
            results.append((path, exc))
    return results


def scan_to_text(results: list[tuple[Path, FontInfo | FontError]]) -> str:
    """Plain-English listing for ``fontsort --scan``."""
    if not results:
        return "No font files found."
    lines = []
    for path, info in results:
        if isinstance(info, FontError):
            lines.append(f"{path.name}: unreadable — {info}")
        else:
            style = "" if info.style.lower() == "regular" else f" {info.style}"
            extra = f" ({info.fonts_in_collection} fonts)" if info.kind == "TTC" else ""
            lines.append(f"{path.name}: {info.family}{style}{extra}")
    return "\n".join(lines)


def scan_to_json(results: list[tuple[Path, FontInfo | FontError]]) -> str:
    """Machine-readable listing for ``fontsort --scan --format json``."""
    out = []
    for path, info in results:
        if isinstance(info, FontError):
            out.append({"file": str(path), "error": str(info)})
        else:
            out.append({
                "file": str(path),
                "family": info.family,
                "style": info.style,
                "full_name": info.full_name,
                "kind": info.kind,
                "fonts_in_collection": info.fonts_in_collection,
            })
    return json.dumps(out, indent=2)
