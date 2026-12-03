"""Tests for sorting: moves, duplicates, dry runs, collisions."""

from pathlib import Path

import pytest

from conftest import build_ttf, write_font
from fontsort.sorter import scan_folder, sort_folder


def make_messy_folder(base: Path) -> Path:
    """A folder the way a real downloads folder looks: random names, a duplicate, junk."""
    folder = base / "fonts"
    folder.mkdir()
    write_font(folder / "a1b2c3.ttf", build_ttf("Inter", "Bold"))
    write_font(folder / "Inter-Regular.ttf", build_ttf("Inter", "Regular"))
    write_font(folder / "zzz.otf", build_ttf("JetBrains Mono", "Regular"))
    # Same bytes, different filename — an exact duplicate.
    write_font(folder / "inter-bold-copy.ttf", build_ttf("Inter", "Bold"))
    # A file with a .ttf extension that is not a font at all.
    (folder / "broken.ttf").write_bytes(b"this is not a font file, just text")
    # Not a font — should be left completely alone.
    (folder / "notes.txt").write_text("buy more fonts")
    return folder


def test_sorts_into_family_folders(tmp_path):
    folder = make_messy_folder(tmp_path)
    report = sort_folder(folder)
    assert (folder / "Inter" / "Inter-Bold.ttf").exists()
    assert (folder / "Inter" / "Inter.ttf").exists()
    assert (folder / "JetBrains Mono" / "JetBrains Mono.otf").exists()
    assert report.total_fonts == 5
    assert len(report.moved) == 3


def test_duplicate_set_aside_not_deleted(tmp_path):
    folder = make_messy_folder(tmp_path)
    report = sort_folder(folder)
    assert len(report.duplicates) == 1
    assert (folder / "Duplicates" / "inter-bold-copy.ttf").exists()
    assert not (folder / "inter-bold-copy.ttf").exists()


def test_delete_duplicates_flag(tmp_path):
    folder = make_messy_folder(tmp_path)
    report = sort_folder(folder, delete_duplicates=True)
    assert len(report.deleted_duplicates) == 1
    assert not (folder / "Duplicates").exists()
    assert not (folder / "inter-bold-copy.ttf").exists()


def test_corrupt_font_left_in_place_and_reported(tmp_path):
    folder = make_messy_folder(tmp_path)
    report = sort_folder(folder)
    assert (folder / "broken.ttf").exists()
    assert len(report.unreadable) == 1
    assert "not a TrueType" in report.unreadable[0][1]


def test_quarantine_moves_unreadable(tmp_path):
    folder = make_messy_folder(tmp_path)
    sort_folder(folder, quarantine=True)
    assert (folder / "_unreadable" / "broken.ttf").exists()


def test_non_font_files_untouched(tmp_path):
    folder = make_messy_folder(tmp_path)
    report = sort_folder(folder)
    assert (folder / "notes.txt").exists()
    assert report.skipped_non_fonts == 1


def test_dry_run_moves_nothing(tmp_path):
    folder = make_messy_folder(tmp_path)
    before = sorted(p.name for p in folder.iterdir())
    report = sort_folder(folder, dry_run=True)
    after = sorted(p.name for p in folder.iterdir())
    assert before == after
    assert report.dry_run
    assert len(report.moved) == 3
    assert "Dry run" in report.to_text()


def test_second_run_is_a_noop(tmp_path):
    folder = make_messy_folder(tmp_path)
    sort_folder(folder)
    # Second run needs --recursive: the sorted fonts now live in subfolders.
    report = sort_folder(folder, recursive=True)
    assert not report.moved
    assert len(report.already_sorted) == 3
    assert "Nothing left to move" in report.to_text()


def test_name_collision_gets_numbered_suffix(tmp_path):
    folder = tmp_path / "fonts"
    folder.mkdir()
    # Two different fonts that both want the name "Inter-Bold.ttf":
    # same family+style, different bytes.
    write_font(folder / "one.ttf", build_ttf("Inter", "Bold"))
    write_font(folder / "two.ttf", build_ttf("Inter", "Bold", full_name="Inter Bold Alt"))
    report = sort_folder(folder)
    names = sorted(p.name for p in (folder / "Inter").iterdir())
    assert names == ["Inter-Bold (2).ttf", "Inter-Bold.ttf"]


def test_force_overwrites_with_backup(tmp_path):
    folder = tmp_path / "fonts"
    folder.mkdir()
    target_dir = folder / "Inter"
    target_dir.mkdir()
    # Something already sitting at the target name, different content.
    (target_dir / "Inter-Bold.ttf").write_bytes(b"old file, not a font")
    write_font(folder / "new.ttf", build_ttf("Inter", "Bold"))
    report = sort_folder(folder, force=True, backup=True)
    assert (target_dir / "Inter-Bold.ttf").read_bytes() == build_ttf("Inter", "Bold")
    assert (target_dir / "Inter-Bold.ttf.bak").read_bytes() == b"old file, not a font"


def test_flat_mode_renames_in_place(tmp_path):
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "random123.ttf", build_ttf("Inter", "Bold"))
    sort_folder(folder, group_by_family=False)
    assert (folder / "Inter-Bold.ttf").exists()
    assert not (folder / "Inter").exists()


def test_book_style_is_the_regular_weight(tmp_path):
    # DejaVu and friends call their regular weight "Book" — the filename
    # should not say so.
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "a.ttf", build_ttf("DejaVu Sans", "Book"))
    write_font(folder / "b.ttf", build_ttf("DejaVu Sans", "Book Italic"))
    sort_folder(folder)
    assert (folder / "DejaVu Sans" / "DejaVu Sans.ttf").exists()
    assert (folder / "DejaVu Sans" / "DejaVu Sans-Italic.ttf").exists()


def test_regular_font_has_no_style_in_name(tmp_path):
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "x.ttf", build_ttf("Inter", "Regular"))
    sort_folder(folder)
    assert (folder / "Inter" / "Inter.ttf").exists()


def test_missing_folder_raises():
    with pytest.raises(FileNotFoundError):
        sort_folder(Path("/no/such/folder/anywhere"))


def test_file_instead_of_folder_raises(tmp_path):
    path = tmp_path / "not-a-folder.txt"
    path.write_text("hi")
    with pytest.raises(NotADirectoryError):
        sort_folder(path)


def test_scan_lists_names_without_moving(tmp_path):
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "a.ttf", build_ttf("Inter", "Bold"))
    write_font(folder / "b.ttf", build_ttf("JetBrains Mono", "Regular"))
    (folder / "broken.ttf").write_bytes(b"junk")
    results = scan_folder(folder)
    assert len(results) == 3
    by_name = {p.name: info for p, info in results}
    assert by_name["a.ttf"].family == "Inter"
    assert by_name["b.ttf"].style == "Regular"
    assert isinstance(by_name["broken.ttf"], Exception)
    # Nothing moved.
    assert (folder / "a.ttf").exists()


def test_json_report_is_valid_json(tmp_path):
    import json

    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "a.ttf", build_ttf("Inter", "Bold"))
    report = sort_folder(folder, dry_run=True)
    parsed = json.loads(json.dumps(report.to_dict()))
    assert parsed["total_fonts"] == 1
    assert parsed["moved"][0]["family"] == "Inter"


def test_family_with_slash_cannot_escape(tmp_path):
    # A hostile family name must not create folders outside the target.
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "evil.ttf", build_ttf("A/B Test", "Bold"))
    sort_folder(folder)
    assert (folder / "A B Test" / "A B Test-Bold.ttf").exists()
    assert not (tmp_path / "A").exists()
