"""Tests for the name-table parser."""

import struct

import pytest

from conftest import build_ttc, build_ttf
from fontsort.fontinfo import (
    CorruptFontError,
    FontInfo,
    NoNameTableError,
    NotAFontError,
    read_font_info,
)


def test_reads_family_and_style():
    info = read_font_info(build_ttf("Inter", "Bold"))
    assert info.family == "Inter"
    assert info.style == "Bold"
    assert info.kind == "TTF"


def test_regular_style_kept_as_is():
    info = read_font_info(build_ttf("Inter", "Regular"))
    assert info.style == "Regular"


def test_typographic_names_win_over_legacy_names():
    # Some fonts put a short name in ID 1 and the real family in ID 16.
    info = read_font_info(
        build_ttf("Inter", "Bold", typographic_family="Inter Display",
                  typographic_style="SemiBold")
    )
    assert info.family == "Inter Display"
    assert info.style == "SemiBold"


def test_full_and_postscript_names():
    info = read_font_info(build_ttf("Inter", "Bold"))
    assert info.full_name == "Inter Bold"
    assert info.postscript_name == "Inter-Bold"


def test_mac_roman_records_decode():
    # Old Mac fonts store names in Mac Roman, not UTF-16.
    info = read_font_info(build_ttf("Charcoal", "Regular", platform=1, encoding=0))
    assert info.family == "Charcoal"
    assert info.style == "Regular"


def test_otf_magic_recognised():
    info = read_font_info(build_ttf("MyFont", "Light", magic=b"OTTO"))
    assert info.kind == "OTF"
    assert info.family == "MyFont"


def test_collection_reads_first_font():
    data = build_ttc([
        build_ttf("Noto Sans", "Regular"),
        build_ttf("Noto Serif", "Bold"),
    ])
    info = read_font_info(data)
    assert info.kind == "TTC"
    assert info.family == "Noto Sans"
    assert info.fonts_in_collection == 2


def test_empty_file_is_corrupt():
    with pytest.raises(CorruptFontError):
        read_font_info(b"")


def test_text_file_is_not_a_font():
    with pytest.raises(NotAFontError):
        read_font_info(b"hello, this is just a text file, honest")


def test_truncated_name_table_is_corrupt():
    data = bytearray(build_ttf("Inter", "Bold"))
    del data[-10:]  # chop the end off the name table
    with pytest.raises(CorruptFontError):
        read_font_info(bytes(data))


def test_missing_name_table():
    # A valid offset table with zero tables: nothing to read names from.
    import struct

    data = struct.pack(">IHHHH", 0x00010000, 0, 0, 0, 0)
    with pytest.raises(NoNameTableError):
        read_font_info(data)


def test_name_table_without_family_name():
    from conftest import build_name_table

    name_table = build_name_table([(3, 1, 0x409, 2, "Bold".encode("utf-16-be"))])
    data = (
        struct.pack(">IHHHH", 0x00010000, 1, 16, 0, 0)
        + struct.pack(">4sIII", b"name", 0, 28, len(name_table))
        + name_table
    )
    with pytest.raises(NoNameTableError):
        read_font_info(data)


def test_english_record_preferred_over_other_language():
    import struct

    from conftest import build_name_table

    records = [
        (3, 1, 0x407, 1, "Deutsch Familie".encode("utf-16-be")),
        (3, 1, 0x409, 1, "English Family".encode("utf-16-be")),
    ]
    name_table = build_name_table(records)
    data = (
        struct.pack(">IHHHH", 0x00010000, 1, 16, 0, 0)
        + struct.pack(">4sIII", b"name", 0, 28, len(name_table))
        + name_table
    )
    assert read_font_info(data).family == "English Family"


def test_whitespace_stripped_from_names():
    info = read_font_info(build_ttf("  Padded Sans  ", "  Bold  "))
    assert info.family == "Padded Sans"
    assert info.style == "Bold"


def test_read_font_file_round_trip(tmp_path):
    from fontsort.fontinfo import read_font_file

    path = tmp_path / "somefont.ttf"
    path.write_bytes(build_ttf("Round Trip", "Italic"))
    info = read_font_file(str(path))
    assert isinstance(info, FontInfo)
    assert (info.family, info.style) == ("Round Trip", "Italic")
