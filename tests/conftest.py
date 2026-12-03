"""Helpers to build tiny but valid font files for tests.

A real font file is mostly tables I don't need. For testing the name
parser, a file with just a ``name`` table is enough — and building it
by hand here means the tests never depend on a font file checked into
the repo.
"""

from __future__ import annotations

import struct


def build_name_table(records: list[tuple[int, int, int, int, bytes]]) -> bytes:
    """Build a format-0 name table from (platform, encoding, language, name_id, raw) records."""
    header = struct.pack(">HHH", 0, len(records), 6 + 12 * len(records))
    entries = b""
    storage = b""
    for platform_id, encoding_id, language_id, name_id, raw in records:
        entries += struct.pack(
            ">HHHHHH", platform_id, encoding_id, language_id,
            name_id, len(raw), len(storage),
        )
        storage += raw
    return header + entries + storage


def build_ttf(
    family: str = "Test Sans",
    style: str = "Regular",
    *,
    full_name: str | None = None,
    typographic_family: str | None = None,
    typographic_style: str | None = None,
    platform: int = 3,
    encoding: int = 1,
    language: int = 0x409,
    magic: bytes = b"\x00\x01\x00\x00",
    extra_records: list[tuple[int, int, int, int, bytes]] | None = None,
) -> bytes:
    """Build a minimal font with only a name table.

    Strings are encoded the way the platform would: UTF-16BE for
    Windows (platform 3), Mac Roman for Macintosh (platform 1).
    """
    if platform == 1:
        encode = lambda text: text.encode("mac_roman")
    else:
        encode = lambda text: text.encode("utf-16-be")
    records = [
        (platform, encoding, language, 1, encode(family)),
        (platform, encoding, language, 2, encode(style)),
        (platform, encoding, language, 4, encode(full_name or f"{family} {style}")),
        (platform, encoding, language, 6, encode(family.replace(" ", "") + "-" + style)),
    ]
    if typographic_family is not None:
        records.append((platform, encoding, language, 16, encode(typographic_family)))
    if typographic_style is not None:
        records.append((platform, encoding, language, 17, encode(typographic_style)))
    if extra_records:
        records.extend(extra_records)
    name_table = build_name_table(records)
    offset_table = struct.pack(">IHHHH", struct.unpack(">I", magic)[0], 1, 16, 0, 0)
    table_record = struct.pack(">4sIII", b"name", 0, 12 + 16, len(name_table))
    return offset_table + table_record + name_table


def build_ttc(fonts: list[bytes]) -> bytes:
    """Wrap font binaries in a TrueType Collection."""
    header_size = 12 + 4 * len(fonts)
    offsets = []
    body = b""
    cursor = header_size
    for font in fonts:
        offsets.append(cursor)
        body += font
        cursor += len(font)
    header = struct.pack(">4sII", b"ttcf", 0x00010000, len(fonts))
    header += b"".join(struct.pack(">I", off) for off in offsets)
    return header + body


def write_font(path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
