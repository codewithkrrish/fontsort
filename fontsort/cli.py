"""Command line for fontsort — thin on purpose.

All the real work lives in sorter.py and fontinfo.py; this file only
parses flags, calls them, and prints the result. Exit codes: 0 for
success, 1 for a problem with the folder or the files in it, 2 for bad
flags (argparse's own). Errors go to stderr in one plain line — a user
should never see a traceback for a typo'd folder name.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import __version__
from .sorter import scan_folder, scan_to_json, scan_to_text, sort_folder

PROG = "fontsort"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description="Sort a messy folder of fonts into family folders, "
        "renamed by what each font actually calls itself.",
    )
    parser.add_argument("folder", help="folder full of .ttf / .otf / .ttc files")
    parser.add_argument(
        "--scan", action="store_true",
        help="only list what each font calls itself — move nothing",
    )
    parser.add_argument(
        "-r", "--recursive", action="store_true",
        help="also sort fonts in subfolders",
    )
    parser.add_argument(
        "--dry-run", action="store_true",
        help="show what would happen, move nothing",
    )
    parser.add_argument(
        "--force", action="store_true",
        help="replace a file that already has the target name "
        "(default: keep both, add ' (2)' to the new one)",
    )
    parser.add_argument(
        "--backup", action="store_true",
        help="with --force, keep a .bak copy of any file being replaced",
    )
    parser.add_argument(
        "--delete-duplicates", action="store_true",
        help="delete exact duplicate files instead of setting them aside",
    )
    parser.add_argument(
        "--quarantine", action="store_true",
        help="move unreadable files into _unreadable/ instead of leaving them",
    )
    parser.add_argument(
        "--flat", action="store_true",
        help="rename in place, don't group into family folders",
    )
    parser.add_argument(
        "--format", choices=("text", "json"), default="text",
        help="report format (default: text)",
    )
    parser.add_argument(
        "-q", "--quiet", action="store_true",
        help="print nothing on success",
    )
    parser.add_argument(
        "--version", action="version", version=f"{PROG} {__version__}",
    )
    return parser


def _fail(message: str) -> int:
    print(f"{PROG}: {message}", file=sys.stderr)
    return 1


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    folder = Path(args.folder)

    if args.scan:
        try:
            results = scan_folder(folder, recursive=args.recursive)
        except (FileNotFoundError, NotADirectoryError) as exc:
            return _fail(str(exc))
        except OSError as exc:
            return _fail(f"could not read {folder}: {exc.strerror or exc}")
        if not args.quiet:
            if args.format == "json":
                print(scan_to_json(results))
            else:
                print(scan_to_text(results))
        return 0

    try:
        report = sort_folder(
            folder,
            dry_run=args.dry_run,
            force=args.force,
            backup=args.backup,
            delete_duplicates=args.delete_duplicates,
            quarantine=args.quarantine,
            recursive=args.recursive,
            group_by_family=not args.flat,
        )
    except (FileNotFoundError, NotADirectoryError) as exc:
        return _fail(str(exc))
    except OSError as exc:
        return _fail(f"could not sort {folder}: {exc.strerror or exc}")

    if not args.quiet:
        if args.format == "json":
            print(json.dumps(report.to_dict(), indent=2))
        else:
            print(report.to_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
