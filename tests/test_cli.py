"""Tests for the CLI: exit codes, messages, no tracebacks for user errors."""

import pytest

from conftest import build_ttf, write_font
from fontsort.cli import main


def test_missing_folder_exits_1_with_plain_message(tmp_path, capsys):
    code = main([str(tmp_path / "nope")])
    assert code == 1
    err = capsys.readouterr().err
    assert err.startswith("fontsort: no such folder")
    assert "Traceback" not in err


def test_file_instead_of_folder(tmp_path, capsys):
    path = tmp_path / "file.txt"
    path.write_text("x")
    code = main([str(path)])
    assert code == 1
    assert "not a folder" in capsys.readouterr().err


def test_scan_prints_family_names(tmp_path, capsys):
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "a.ttf", build_ttf("Inter", "Bold"))
    code = main(["--scan", str(folder)])
    assert code == 0
    out = capsys.readouterr().out
    assert "Inter Bold" in out


def test_dry_run_reports_without_moving(tmp_path, capsys):
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "a.ttf", build_ttf("Inter", "Bold"))
    code = main(["--dry-run", str(folder)])
    assert code == 0
    assert "Dry run" in capsys.readouterr().out
    assert (folder / "a.ttf").exists()


def test_json_format_is_parseable(tmp_path, capsys):
    import json

    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "a.ttf", build_ttf("Inter", "Bold"))
    code = main(["--format", "json", str(folder)])
    assert code == 0
    parsed = json.loads(capsys.readouterr().out)
    assert parsed["moved"][0]["family"] == "Inter"


def test_quiet_prints_nothing(tmp_path, capsys):
    folder = tmp_path / "fonts"
    folder.mkdir()
    write_font(folder / "a.ttf", build_ttf("Inter", "Bold"))
    code = main(["--quiet", str(folder)])
    assert code == 0
    assert capsys.readouterr().out == ""


def test_bad_flag_exits_2(capsys):
    with pytest.raises(SystemExit) as exc:
        main(["--not-a-real-flag", "."])
    assert exc.value.code == 2
