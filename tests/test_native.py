"""Tests for the built-in stdlib fallback converters."""

from __future__ import annotations

import csv
import json
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from pathlib import Path

import pytest

from uc.native import NATIVE_WARNING, NativeError, has, native_convert, native_pairs


def _convert(
    tmp_path: Path, name: str, source_ext: str, target_ext: str, content: str | bytes
) -> Path:
    source = tmp_path / f"{name}.{source_ext}"
    if isinstance(content, bytes):
        source.write_bytes(content)
    else:
        source.write_text(content, encoding="utf-8")
    target = tmp_path / f"{name}.{target_ext}"
    native_convert(source, target, source_ext, target_ext)
    return target


# --- registry --------------------------------------------------------------------


def test_has_normalizes_extensions() -> None:
    assert has("md", "html")
    assert has(".MD", "HTML")
    assert not has("mp4", "mkv")  # video is deliberately not native


def test_native_pairs_sorted_and_unique() -> None:
    pairs = native_pairs()
    assert pairs == sorted(pairs)
    assert len(pairs) == len(set(pairs))
    assert ("md", "html") in pairs


def test_unknown_pair_raises(tmp_path: Path) -> None:
    source = tmp_path / "a.zzz"
    source.write_text("x", encoding="utf-8")
    with pytest.raises(NativeError):
        native_convert(source, tmp_path / "a.yyy", "zzz", "yyy")


def test_failure_is_wrapped(tmp_path: Path) -> None:
    # A plain text file is not a valid docx (zip); the error must be wrapped.
    source = tmp_path / "a.txt"
    source.write_text("not a zip", encoding="utf-8")
    with pytest.raises(NativeError):
        native_convert(source, tmp_path / "b.txt", "docx", "txt")


# --- text ------------------------------------------------------------------------


def test_md_to_html(tmp_path: Path) -> None:
    target = _convert(
        tmp_path,
        "doc",
        "md",
        "html",
        "# Title\n\nSome **bold** and `code`.\n\n- one\n- two\n\n1. first\n",
    )
    html = target.read_text(encoding="utf-8")
    assert "<h1>Title</h1>" in html
    assert "<strong>bold</strong>" in html
    assert "<code>code</code>" in html
    assert "<li>one</li>" in html
    assert "<ol>" in html


def test_html_to_txt(tmp_path: Path) -> None:
    html = (
        "<html><body><h1>Head</h1><p>Body text.</p>"
        "<script>var x = 1;</script><style>p{color:red}</style></body></html>"
    )
    target = _convert(tmp_path, "page", "html", "txt", html)
    text = target.read_text(encoding="utf-8")
    assert "Head" in text
    assert "Body text." in text
    assert "var x" not in text
    assert "color:red" not in text


def test_txt_roundtrips(tmp_path: Path) -> None:
    original = "First paragraph.\n\nSecond paragraph.\n"
    html = _convert(tmp_path, "t", "txt", "html", original)
    assert "<p>First paragraph.</p>" in html.read_text(encoding="utf-8")
    back = tmp_path / "t.txt"
    native_convert(html, back, "html", "txt")
    assert "First paragraph." in back.read_text(encoding="utf-8")
    md = _convert(tmp_path, "m", "txt", "md", original)
    assert md.read_text(encoding="utf-8") == original


def test_md_to_txt_strips_markup(tmp_path: Path) -> None:
    target = _convert(tmp_path, "doc", "md", "txt", "# Heading\n\n**bold** text\n")
    text = target.read_text(encoding="utf-8")
    assert "Heading" in text
    assert "**" not in text


# --- data ------------------------------------------------------------------------


def test_csv_json_roundtrip(tmp_path: Path) -> None:
    content = "name,age\nAlice,30\nBob,25\n"
    js = _convert(tmp_path, "d", "csv", "json", content)
    records = json.loads(js.read_text(encoding="utf-8"))
    assert records == [{"name": "Alice", "age": "30"}, {"name": "Bob", "age": "25"}]
    back = _convert(tmp_path, "d2", "json", "csv", js.read_text(encoding="utf-8"))
    assert "Alice" in back.read_text(encoding="utf-8")


def test_json_object_to_csv(tmp_path: Path) -> None:
    target = _convert(tmp_path, "one", "json", "csv", '{"a": 1, "b": 2}')
    rows = list(csv.reader(target.read_text(encoding="utf-8").splitlines()))
    assert rows == [["a", "b"], ["1", "2"]]


def test_csv_tsv_roundtrip(tmp_path: Path) -> None:
    content = "a,b\n1,2\n"
    tsv = _convert(tmp_path, "d", "csv", "tsv", content)
    tsv_text = tsv.read_text(encoding="utf-8")
    assert "\t" in tsv_text
    back = _convert(tmp_path, "d2", "tsv", "csv", tsv_text)
    assert back.read_text(encoding="utf-8") == content


def test_csv_to_xml_wellformed(tmp_path: Path) -> None:
    target = _convert(tmp_path, "d", "csv", "xml", "name,note\nAlice,<b>x</b>\n")
    root = ET.fromstring(target.read_text(encoding="utf-8"))
    record = root.find("record")
    assert record is not None
    assert record.find("name").text == "Alice"
    assert record.find("note").text == "<b>x</b>"


# --- office ----------------------------------------------------------------------


def test_csv_xlsx_roundtrip(tmp_path: Path) -> None:
    content = "name,qty\nAlice,30\nBob,25\n"
    xlsx = _convert(tmp_path, "sheet", "csv", "xlsx", content)
    assert zipfile.is_zipfile(xlsx)
    back = _convert(tmp_path, "sheet2", "xlsx", "csv", xlsx.read_bytes())
    rows = list(csv.reader(back.read_text(encoding="utf-8").splitlines()))
    assert rows == [["name", "qty"], ["Alice", "30"], ["Bob", "25"]]


def test_txt_docx_roundtrip(tmp_path: Path) -> None:
    content = "First para.\n\nSecond para.\n"
    docx = _convert(tmp_path, "note", "txt", "docx", content)
    assert zipfile.is_zipfile(docx)
    txt = _convert(tmp_path, "note2", "docx", "txt", docx.read_bytes())
    text = txt.read_text(encoding="utf-8")
    assert "First para." in text
    assert "Second para." in text


def test_docx_to_md_and_html(tmp_path: Path) -> None:
    docx = _convert(tmp_path, "note", "txt", "docx", "Hello world.\n")
    md = _convert(tmp_path, "note_md", "docx", "md", docx.read_bytes())
    assert "Hello world." in md.read_text(encoding="utf-8")
    html = _convert(tmp_path, "note_html", "docx", "html", docx.read_bytes())
    assert "<p>Hello world.</p>" in html.read_text(encoding="utf-8")


def test_pptx_to_txt(tmp_path: Path) -> None:
    slide = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        "<p:cSld><p:spTree><p:sp><p:txBody><a:p><a:r>"
        "<a:t>First slide text</a:t>"
        "</a:r></a:p></p:txBody></p:sp></p:spTree></p:cSld></p:sld>"
    )
    pptx = tmp_path / "deck.pptx"
    with zipfile.ZipFile(pptx, "w") as archive:
        archive.writestr("ppt/slides/slide1.xml", slide)
    target = tmp_path / "deck.txt"
    native_convert(pptx, target, "pptx", "txt")
    text = target.read_text(encoding="utf-8")
    assert "Slide 1" in text
    assert "First slide text" in text


# --- images ----------------------------------------------------------------------


def _make_png(width: int, height: int, rows: list[list[tuple[int, int, int, int]]]) -> bytes:
    def chunk(chunk_type: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + chunk_type
            + payload
            + struct.pack(">I", zlib.crc32(chunk_type + payload) & 0xFFFFFFFF)
        )

    raw = b"".join(b"\x00" + bytes(v for pixel in row for v in pixel) for row in rows)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


def test_png_bmp_roundtrip(tmp_path: Path) -> None:
    from uc import native

    pixels = [
        [(255, 0, 0, 255), (0, 255, 0, 255)],
        [(0, 0, 255, 255), (10, 20, 30, 255)],
    ]
    png = tmp_path / "img.png"
    png.write_bytes(_make_png(2, 2, pixels))
    bmp = tmp_path / "img.bmp"
    native_convert(png, bmp, "png", "bmp")
    data = bmp.read_bytes()
    assert data[:2] == b"BM"
    assert struct.unpack("<I", data[18:22])[0] == 2  # width
    assert struct.unpack("<I", data[22:26])[0] == 2  # height
    back = tmp_path / "img2.png"
    native_convert(bmp, back, "bmp", "png")
    width, height, rows = native._png_decode(back.read_bytes())
    assert (width, height) == (2, 2)
    assert rows[0][0][:3] == (255, 0, 0)
    assert rows[1][1][:3] == (10, 20, 30)


def test_png_decode_filters(tmp_path: Path) -> None:
    # Exercise Sub/Up/Average/Paeth filters via a hand-built PNG.
    from uc import native

    def chunk(chunk_type: bytes, payload: bytes) -> bytes:
        return (
            struct.pack(">I", len(payload))
            + chunk_type
            + payload
            + struct.pack(">I", zlib.crc32(chunk_type + payload) & 0xFFFFFFFF)
        )

    width = height = 4
    # row0: filter Sub; row1: filter Up; row2: filter Average; row3: filter Paeth
    base_pixels = [
        [(255, 0, 0, 255)] * width,
        [(0, 255, 0, 255)] * width,
        [(0, 0, 255, 255)] * width,
        [(255, 255, 0, 255)] * width,
    ]
    raw = bytearray()
    previous = bytearray()
    filters = [1, 2, 3, 4]
    for y, filter_type in enumerate(filters):
        row = base_pixels[y]
        flat = bytearray(v for pixel in row for v in pixel)
        encoded = bytearray()
        for i in range(len(flat)):
            left = flat[i - 4] if i >= 4 else 0
            up = previous[i] if i < len(previous) else 0
            up_left = previous[i - 4] if (i >= 4 and i - 4 < len(previous)) else 0
            if filter_type == 1:
                value = flat[i] - left
            elif filter_type == 2:
                value = flat[i] - up
            elif filter_type == 3:
                value = flat[i] - ((left + up) >> 1)
            else:
                value = flat[i] - native._paeth(left, up, up_left)
            encoded.append(value & 0xFF)
        raw.append(filter_type)
        raw.extend(encoded)
        previous = flat
    png_bytes = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + chunk(b"IEND", b"")
    )
    png_path = tmp_path / "filtered.png"
    png_path.write_bytes(png_bytes)
    decoded_w, decoded_h, rows = native._png_decode(png_bytes)
    assert (decoded_w, decoded_h) == (width, height)
    for y, expected in enumerate(base_pixels):
        assert rows[y] == expected


def test_native_warning_constant() -> None:
    assert "built-in" in NATIVE_WARNING.lower()
