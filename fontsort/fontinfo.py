"""Read family and style names out of TTF, OTF and TTC font files.

Pure standard library, no dependencies. The whole point of this module is
that you don't need fontTools installed just to find out what a font calls
itself — the ``name`` table in a font file is a simple structure, and this
reads it directly.

Only the name table is parsed, so a file with a damaged glyph table still
reports its names fine. A file with no name table at all is not a font I
can do anything with, and that is reported as an error, not silently
skipped.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

# Name IDs from the OpenType spec — the only ones I care about.
NAME_FAMILY = 1
NAME_SUBFAMILY = 2
NAME_FULL_NAME = 4
NAME_POSTSCRIPT = 6
NAME_TYPOGRAPHIC_FAMILY = 16
NAME_TYPOGRAPHIC_SUBFAMILY = 17

# Language IDs, in the order I prefer them. en-US first, then "any
# language" records, then whatever is left.
_PREFERRED_LANGUAGES = (0x0409, 0x0000)

# sfnt versions I recognise. 0x00010000 is TrueType, OTTO is CFF-based
# OpenType, "true" is the old Mac TrueType marker.
_SFNT_TRUE = 0x00010000
_SFNT_OTTO = b"OTTO"
_SFNT_TRUE_TAG = b"true"
_TTC_TAG = b"ttcf"

# The smallest a font file can be and still hold an offset table.
_MIN_FONT_SIZE = 12


class FontError(Exception):
    """Base class for anything wrong with a font file."""


class NotAFontError(FontError):
    """The file does not start with any recognised font magic."""


class CorruptFontError(FontError):
    """The file looks like a font but its tables are truncated or broken."""


class NoNameTableError(FontError):
    """The font has no name table, so there is nothing to read names from."""


@dataclass(frozen=True)
class FontInfo:
    """What a font file calls itself.

    ``family`` and ``style`` are the display names, e.g. family "Inter",
    style "SemiBold Italic". ``style`` is "Regular" when the font says so
    (or says nothing at all — most Regular fonts do say it, some don't).
    """

    family: str
    style: str
    full_name: str
    postscript_name: str
    kind: str  # "TTF", "OTF" or "TTC"
    fonts_in_collection: int = 1


def _decode_record(platform_id: int, encoding_id: int, raw: bytes) -> str:
    """Decode one raw name record using the platform's encoding.

    Windows (platform 3) and Unicode (platform 0) records are UTF-16BE.
    Macintosh (platform 1) records are Mac Roman. Anything else gets a
    best-effort try: UTF-16BE first, then Latin-1, so a weird record still
    yields something readable instead of crashing the whole run.
    """
    if platform_id in (0, 3):
        try:
            return raw.decode("utf-16-be")
        except UnicodeDecodeError:
            return raw.decode("utf-16-be", errors="replace")
    if platform_id == 1 and encoding_id == 0:
        return raw.decode("mac_roman", errors="replace")
    try:
        return raw.decode("utf-16-be")
    except UnicodeDecodeError:
        return raw.decode("latin-1", errors="replace")


def _clean(text: str) -> str:
    """Strip surrounding whitespace and stray NULs from a name string."""
    return text.strip().strip("\x00").strip()


def _parse_name_table(data: bytes, offset: int, length: int) -> list[tuple[int, int, int, int, bytes]]:
    """Parse one name table into (platform, encoding, language, name_id, raw) records."""
    if offset + 6 > len(data) or offset + length > len(data):
        raise CorruptFontError("name table runs past the end of the file")
    table = data[offset : offset + length]
    _format, count, string_offset = struct.unpack_from(">HHH", table, 0)
    records: list[tuple[int, int, int, int, bytes]] = []
    for i in range(count):
        rec_off = 6 + i * 12
        if rec_off + 12 > len(table):
            raise CorruptFontError("name table record runs past the end of the table")
        platform_id, encoding_id, language_id, name_id, str_len, str_off = struct.unpack_from(
            ">HHHHHH", table, rec_off
        )
        start = string_offset + str_off
        end = start + str_len
        if end > len(table):
            raise CorruptFontError("name string runs past the end of the name table")
        records.append((platform_id, encoding_id, language_id, name_id, table[start:end]))
    return records


def _parse_offset_table(data: bytes, base: int = 0) -> dict[str, tuple[int, int]]:
    """Return {tag: (offset, length)} for the tables in one sfnt font.

    Offsets in a font's table directory are relative to the start of that
    font — for a font inside a TTC that is ``base`` bytes into the file —
    so the returned offsets are absolute file offsets.
    """
    if base + _MIN_FONT_SIZE > len(data):
        raise CorruptFontError("file is too short to hold a font header")
    _version, num_tables = struct.unpack_from(">IH", data, base)
    tables: dict[str, tuple[int, int]] = {}
    for i in range(num_tables):
        rec_off = base + 12 + i * 16
        if rec_off + 16 > len(data):
            raise CorruptFontError("table directory runs past the end of the file")
        tag, _checksum, offset, length = struct.unpack_from(">4sIII", data, rec_off)
        tables[tag.decode("latin-1")] = (base + offset, length)
    return tables


def _info_from_tables(data: bytes, tables: dict[str, tuple[int, int]], kind: str) -> FontInfo:
    if "name" not in tables:
        raise NoNameTableError("font has no name table to read names from")
    offset, length = tables["name"]
    records = _parse_name_table(data, offset, length)

    def pick(name_id: int) -> str | None:
        wanted = [r for r in records if r[3] == name_id]
        if not wanted:
            return None
        for lang in _PREFERRED_LANGUAGES:
            for platform_id, encoding_id, language_id, _nid, raw in wanted:
                if language_id == lang:
                    return _clean(_decode_record(platform_id, encoding_id, raw))
        platform_id, encoding_id, _language_id, _nid, raw = wanted[0]
        return _clean(_decode_record(platform_id, encoding_id, raw))

    # Typographic names (16/17) win over legacy names (1/2) when present —
    # that is what the spec says to prefer, and it is what fixes fonts
    # whose family name 1 is truncated to four faces.
    family = pick(NAME_TYPOGRAPHIC_FAMILY) or pick(NAME_FAMILY)
    style = pick(NAME_TYPOGRAPHIC_SUBFAMILY) or pick(NAME_SUBFAMILY)
    full_name = pick(NAME_FULL_NAME) or ""
    postscript = pick(NAME_POSTSCRIPT) or ""

    if not family:
        raise NoNameTableError("name table has no family name (name ID 1 or 16)")
    return FontInfo(
        family=family,
        style=style or "Regular",
        full_name=full_name,
        postscript_name=postscript,
        kind=kind,
    )


def read_font_info(data: bytes) -> FontInfo:
    """Read the names out of one font file's bytes.

    Handles TrueType (.ttf), CFF OpenType (.otf) and TrueType Collections
    (.ttc — reads the first font in the collection, since a collection
    shares one family). Raises a FontError subclass on anything unreadable.
    """
    if len(data) < _MIN_FONT_SIZE:
        raise CorruptFontError("file is too short to be a font (%d bytes)" % len(data))

    if data[:4] == _TTC_TAG:
        _tag, _version, num_fonts = struct.unpack_from(">4sII", data, 0)
        if num_fonts < 1:
            raise CorruptFontError("font collection lists zero fonts")
        if 12 + 4 > len(data):
            raise CorruptFontError("font collection header is truncated")
        first_offset = struct.unpack_from(">I", data, 12)[0]
        tables = _parse_offset_table(data, first_offset)
        info = _info_from_tables(data, tables, kind="TTC")
        return FontInfo(
            family=info.family,
            style=info.style,
            full_name=info.full_name,
            postscript_name=info.postscript_name,
            kind="TTC",
            fonts_in_collection=num_fonts,
        )

    if data[:4] == _SFNT_OTTO:
        kind = "OTF"
    elif struct.unpack_from(">I", data, 0)[0] == _SFNT_TRUE or data[:4] == _SFNT_TRUE_TAG:
        kind = "TTF"
    else:
        raise NotAFontError("not a TrueType, OpenType or TTC font file")

    tables = _parse_offset_table(data)
    return _info_from_tables(data, tables, kind=kind)


def read_font_file(path: str) -> FontInfo:
    """Read the names out of a font file on disk."""
    with open(path, "rb") as handle:
        return read_font_info(handle.read())
