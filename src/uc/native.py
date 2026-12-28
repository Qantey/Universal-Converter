"""Built-in fallback converters using only the Python standard library.

Philosophy: the app must always produce *something*, even with zero
external tools installed. External backends (FFmpeg, ImageMagick, ...)
remain the preferred path — better fidelity, speed, and full format
coverage. Native converters are the guaranteed-offline baseline; when
one is used the engine attaches a warning, and installing the dedicated
backend is framed as the improvement option.

Scope (pure stdlib, "basic but works"):

- text:    txt <-> html, md -> html, md -> txt, txt -> md
- data:    csv <-> json, csv <-> tsv, csv -> xml
- office:  xlsx -> csv, docx -> txt/md/html, pptx -> txt,
           csv -> xlsx (minimal writer), txt -> docx (minimal writer)
- image:   png <-> bmp (8-bit, non-interlaced PNG; 24/32-bit BMP)

Not covered by native.py (stdlib-only): video, lossy/complex audio
codecs, and most images beyond png/bmp. Those are handled elsewhere:
:mod:`uc.imaging` (Pillow, a core dependency) covers jpg/gif/webp/tiff/
bmp/ico/tga/ppm; HEIC/AVIF/SVG/PDF and all video/audio still need the
dedicated backend (ImageMagick / FFmpeg), so the app prompts to install it.
"""

from __future__ import annotations

import csv as _csv
import json
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
import zlib
from collections.abc import Callable
from html import escape as _html_escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from uc.errors import UCError


class NativeError(UCError):
    """A built-in conversion failed."""

    exit_code = 3


NATIVE_WARNING = (
    "Used the built-in basic conversion (no external tools needed). "
    "Install the dedicated backend for best fidelity and speed."
)


def _norm(ext: str) -> str:
    return ext.lstrip(".").strip().lower()


# --- text ----------------------------------------------------------------------


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _write_text(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


_MD_CODE_FENCE = re.compile(r"^```(.*)$")
_MD_HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
_MDunordered = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_MD_ORDERED = re.compile(r"^(\s*)\d+[.)]\s+(.*)$")
_MD_HR = re.compile(r"^\s*([-*_])\1{2,}\s*$")


def _md_inline(text: str) -> str:
    escaped = _html_escape(text, quote=False)
    # code spans first so their content is not reformatted
    parts = re.split(r"(`[^`]+`)", escaped)
    out: list[str] = []
    for part in parts:
        if part.startswith("`") and part.endswith("`") and len(part) > 1:
            out.append(f"<code>{part[1:-1]}</code>")
            continue
        part = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', part)
        part = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", part)
        part = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", part)
        out.append(part)
    return "".join(out)


def _md_to_html(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = ["<html>", "<body>"]
    in_code = False
    list_tag: str | None = None
    paragraph: list[str] = []

    def flush_paragraph() -> None:
        nonlocal paragraph
        if paragraph:
            out.append(f"<p>{_md_inline(' '.join(paragraph))}</p>")
            paragraph = []

    def close_list() -> None:
        nonlocal list_tag
        if list_tag:
            out.append(f"</{list_tag}>")
            list_tag = None

    for line in lines:
        fence = _MD_CODE_FENCE.match(line.strip())
        if fence is not None:
            if in_code:
                out.append("</code></pre>")
                in_code = False
            else:
                flush_paragraph()
                close_list()
                lang = fence.group(1).strip()
                cls = f' class="language-{lang}"' if lang else ""
                out.append(f"<pre><code{cls}>")
                in_code = True
            continue
        if in_code:
            out.append(_html_escape(line))
            continue
        stripped = line.strip()
        if not stripped:
            flush_paragraph()
            close_list()
            continue
        heading = _MD_HEADING.match(stripped)
        if heading:
            flush_paragraph()
            close_list()
            level = len(heading.group(1))
            out.append(f"<h{level}>{_md_inline(heading.group(2))}</h{level}>")
            continue
        if _MD_HR.match(stripped):
            flush_paragraph()
            close_list()
            out.append("<hr>")
            continue
        unordered = _MDunordered.match(line)
        if unordered:
            flush_paragraph()
            if list_tag != "ul":
                close_list()
                out.append("<ul>")
                list_tag = "ul"
            out.append(f"<li>{_md_inline(unordered.group(2))}</li>")
            continue
        ordered = _MD_ORDERED.match(line)
        if ordered:
            flush_paragraph()
            if list_tag != "ol":
                close_list()
                out.append("<ol>")
                list_tag = "ol"
            out.append(f"<li>{_md_inline(ordered.group(2))}</li>")
            continue
        paragraph.append(stripped)
    flush_paragraph()
    close_list()
    if in_code:
        out.append("</code></pre>")
    out.extend(["</body>", "</html>"])
    return "\n".join(out)


class _HtmlToText(HTMLParser):
    _BLOCK = {
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "tr",
        "table",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "blockquote",
        "pre",
        "section",
        "article",
        "header",
        "footer",
    }
    _SKIP = {"script", "style"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._chunks: list[str] = []
        self._skip_depth = 0

    def handle_starttag(self, tag: str, attrs: list[Any]) -> None:
        if tag in self._SKIP:
            self._skip_depth += 1
        elif tag in self._BLOCK:
            self._chunks.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag in self._BLOCK:
            self._chunks.append("\n")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._chunks.append(data)

    def text(self) -> str:
        raw = "".join(self._chunks)
        lines = [" ".join(line.split()) for line in raw.split("\n")]
        result: list[str] = []
        for line in lines:
            if line or (result and result[-1] != ""):
                result.append(line)
        while result and result[-1] == "":
            result.pop()
        return "\n\n".join(result) + "\n"


def _html_to_txt(text: str) -> str:
    parser = _HtmlToText()
    parser.feed(text)
    parser.close()
    return parser.text()


def _txt_to_html(text: str) -> str:
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    body = "\n".join("<p>" + _html_escape(p).replace("\n", "<br>\n") + "</p>" for p in paragraphs)
    return f"<html>\n<body>\n{body}\n</body>\n</html>\n"


def _txt_to_md(text: str) -> str:
    return text if text.endswith("\n") else text + "\n"


def _md_to_txt(text: str) -> str:
    out: list[str] = []
    in_code = False
    for line in text.splitlines():
        if line.strip().startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            out.append(line)
            continue
        stripped = line.strip()
        heading = _MD_HEADING.match(stripped)
        if heading:
            out.append(heading.group(2))
            continue
        if _MD_HR.match(stripped):
            out.append("")
            continue
        item = _MDunordered.match(line) or _MD_ORDERED.match(line)
        if item:
            out.append(f"  - {item.group(2)}")
            continue
        out.append(line)
    result = "\n".join(out)
    # strip inline markup
    result = re.sub(r"`([^`]+)`", r"\1", result)
    result = re.sub(r"\*\*([^*]+)\*\*", r"\1", result)
    result = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"\1", result)
    result = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r"\1 (\2)", result)
    return result if result.endswith("\n") else result + "\n"


# --- data ----------------------------------------------------------------------


def _read_csv_rows(path: Path, delimiter: str = ",") -> list[list[str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        return [list(row) for row in _csv.reader(handle, delimiter=delimiter)]


def _csv_to_json(source: Path, target: Path) -> None:
    rows = _read_csv_rows(source)
    if not rows:
        _write_text(target, "[]\n")
        return
    header, *body = rows
    records = [dict(zip(header, row, strict=False)) for row in body]
    _write_text(target, json.dumps(records, indent=2, ensure_ascii=False) + "\n")


def _records_from_json(path: Path) -> list[dict[str, Any]]:
    data = json.loads(_read_text(path))
    if isinstance(data, dict):
        return [data]
    if isinstance(data, list):
        return [item for item in data if isinstance(item, dict)]
    raise NativeError("JSON must be an object or a list of objects")


def _json_to_csv(source: Path, target: Path) -> None:
    records = _records_from_json(source)
    if not records:
        target.write_text("", encoding="utf-8")
        return
    keys: list[str] = []
    for record in records:
        for key in record:
            if key not in keys:
                keys.append(key)
    with target.open("w", newline="", encoding="utf-8") as handle:
        writer = _csv.writer(handle)
        writer.writerow(keys)
        for record in records:
            writer.writerow(
                [
                    ""
                    if record.get(key) is None
                    else json.dumps(record.get(key))
                    if isinstance(record.get(key), (dict, list))
                    else record.get(key, "")
                    for key in keys
                ]
            )


def _csv_to_tsv(source: Path, target: Path) -> None:
    _convert_delimiter(source, target, ",", "\t")


def _tsv_to_csv(source: Path, target: Path) -> None:
    _convert_delimiter(source, target, "\t", ",")


def _convert_delimiter(source: Path, target: Path, src_delim: str, dst_delim: str) -> None:
    rows = _read_csv_rows(source, src_delim)
    with target.open("w", newline="", encoding="utf-8") as handle:
        _csv.writer(handle, delimiter=dst_delim).writerows(rows)


def _csv_to_xml(source: Path, target: Path) -> None:
    rows = _read_csv_rows(source)
    if not rows:
        _write_text(target, '<?xml version="1.0"?>\n<records/>\n')
        return
    header, *body = rows
    parts = ['<?xml version="1.0" encoding="UTF-8"?>', "<records>"]
    for row in body:
        parts.append("  <record>")
        for key, value in zip(header, row, strict=False):
            tag = re.sub(r"[^A-Za-z0-9_]", "_", key) or "field"
            if not tag or tag[0].isdigit():
                tag = f"_{tag}"
            parts.append(f"    <{tag}>{_html_escape(value)}</{tag}>")
        parts.append("  </record>")
    parts.append("</records>")
    _write_text(target, "\n".join(parts) + "\n")


# --- office readers (zip + XML) --------------------------------------------------

_SPREADSHEET_NS = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"


def _xlsx_to_csv(source: Path, target: Path) -> None:
    with zipfile.ZipFile(source) as archive:
        names = set(archive.namelist())
        shared: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(archive.read("xl/sharedStrings.xml"))
            for item in root.findall(f"{{{_SPREADSHEET_NS}}}si"):
                shared.append(
                    "".join(node.text or "" for node in item.iter(f"{{{_SPREADSHEET_NS}}}t"))
                )
        sheet = "xl/worksheets/sheet1.xml"
        if sheet not in names:
            sheets = sorted(n for n in names if n.startswith("xl/worksheets/sheet"))
            if not sheets:
                raise NativeError("workbook contains no worksheets")
            sheet = sheets[0]
        root = ET.fromstring(archive.read(sheet))
    rows_out: list[list[str]] = []
    for row in root.iter(f"{{{_SPREADSHEET_NS}}}row"):
        cells: dict[int, str] = {}
        for cell in row.findall(f"{{{_SPREADSHEET_NS}}}c"):
            ref = cell.get("r") or ""
            letters = re.match(r"([A-Z]+)", ref)
            index = 0
            if letters:
                for char in letters.group(1):
                    index = index * 26 + (ord(char) - 64)
                index -= 1
            cell_type = cell.get("t")
            value = ""
            if cell_type == "s":
                value_node = cell.find(f"{{{_SPREADSHEET_NS}}}v")
                if value_node is not None and value_node.text is not None:
                    position = int(value_node.text)
                    value = shared[position] if position < len(shared) else ""
            elif cell_type == "inlineStr":
                is_node = cell.find(f"{{{_SPREADSHEET_NS}}}is")
                if is_node is not None:
                    value = "".join(
                        node.text or "" for node in is_node.iter(f"{{{_SPREADSHEET_NS}}}t")
                    )
            else:
                value_node = cell.find(f"{{{_SPREADSHEET_NS}}}v")
                if value_node is not None and value_node.text is not None:
                    value = value_node.text
            cells[index] = value
        if cells:
            width = max(cells) + 1
            rows_out.append([cells.get(i, "") for i in range(width)])
    with target.open("w", newline="", encoding="utf-8") as handle:
        _csv.writer(handle).writerows(rows_out)


_WORD_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _docx_paragraphs(source: Path) -> list[tuple[str, str]]:
    with zipfile.ZipFile(source) as archive:
        root = ET.fromstring(archive.read("word/document.xml"))
    paragraphs: list[tuple[str, str]] = []
    for node in root.iter(f"{{{_WORD_NS}}}p"):
        style = ""
        properties = node.find(f"{{{_WORD_NS}}}pPr")
        if properties is not None:
            style_node = properties.find(f"{{{_WORD_NS}}}pStyle")
            if style_node is not None:
                style = style_node.get(f"{{{_WORD_NS}}}val", "")
        text = "".join(run.text or "" for run in node.iter(f"{{{_WORD_NS}}}t"))
        paragraphs.append((style, text))
    return paragraphs


def _docx_to_txt(source: Path, target: Path) -> None:
    paragraphs = _docx_paragraphs(source)
    _write_text(target, "\n\n".join(text for _style, text in paragraphs) + "\n")


_HEADING_STYLES = {
    "Heading1": 1,
    "Heading2": 2,
    "Heading3": 3,
    "Heading4": 4,
    "Heading5": 5,
    "Heading6": 6,
    "Title": 1,
}


def _docx_to_md(source: Path, target: Path) -> None:
    lines: list[str] = []
    for style, text in _docx_paragraphs(source):
        level = _HEADING_STYLES.get(style)
        if level:
            lines.append(f"{'#' * level} {text}")
        elif text:
            lines.append(text)
        lines.append("")
    _write_text(target, "\n".join(lines).rstrip() + "\n")


def _docx_to_html(source: Path, target: Path) -> None:
    body: list[str] = []
    for style, text in _docx_paragraphs(source):
        escaped = _html_escape(text)
        level = _HEADING_STYLES.get(style)
        if level:
            body.append(f"<h{level}>{escaped}</h{level}>")
        elif text:
            body.append(f"<p>{escaped}</p>")
    document = "<html>\n<body>\n" + "\n".join(body) + "\n</body>\n</html>\n"
    _write_text(target, document)


_PRESENTATION_NS = "http://schemas.openxmlformats.org/presentationml/2006/main"
_DRAWING_NS = "http://schemas.openxmlformats.org/drawingml/2006/main"


def _pptx_to_txt(source: Path, target: Path) -> None:
    with zipfile.ZipFile(source) as archive:
        slide_names = sorted(
            (
                name
                for name in archive.namelist()
                if re.fullmatch(r"ppt/slides/slide\d+\.xml", name)
            ),
            key=lambda name: int(re.findall(r"\d+", name)[0]),
        )
        slides: list[str] = []
        for index, name in enumerate(slide_names, start=1):
            root = ET.fromstring(archive.read(name))
            texts = [
                node.text
                for node in root.iter(f"{{{_DRAWING_NS}}}t")
                if node.text and node.text.strip()
            ]
            slides.append(f"--- Slide {index} ---\n" + "\n".join(texts))
    _write_text(target, "\n\n".join(slides) + ("\n" if slides else ""))


# --- office writers (minimal OOXML) ----------------------------------------------

_CONTENT_TYPES_RELS = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" '
    'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="xml" ContentType="application/xml"/>'
)


def _column_letters(index: int) -> str:
    letters = ""
    index += 1
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(65 + remainder) + letters
    return letters


_NUMBER_RE = re.compile(r"^-?\d+(\.\d+)?$")


def _csv_to_xlsx(source: Path, target: Path) -> None:
    rows = _read_csv_rows(source)
    sheet_rows: list[str] = []
    for row_index, row in enumerate(rows, start=1):
        cells: list[str] = []
        for col_index, value in enumerate(row):
            ref = f"{_column_letters(col_index)}{row_index}"
            if value and _NUMBER_RE.match(value):
                cells.append(f'<c r="{ref}"><v>{value}</v></c>')
            else:
                cells.append(
                    f'<c r="{ref}" t="inlineStr"><is><t xml:space="preserve">'
                    f"{_html_escape(value, quote=False)}</t></is></c>"
                )
        sheet_rows.append(f'<row r="{row_index}">{"".join(cells)}</row>')
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<worksheet xmlns="{_SPREADSHEET_NS}">'
        f"<sheetData>{''.join(sheet_rows)}</sheetData></worksheet>"
    )
    content_types = (
        _CONTENT_TYPES_RELS + '<Override PartName="/xl/workbook.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'spreadsheetml.sheet.main+xml"/>' + '<Override PartName="/xl/worksheets/sheet1.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'spreadsheetml.worksheet+xml"/>' + "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="xl/workbook.xml"/>'
        "</Relationships>"
    )
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<workbook xmlns="{_SPREADSHEET_NS}" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
    )
    workbook_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/worksheet" Target="worksheets/sheet1.xml"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("xl/workbook.xml", workbook)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)


def _txt_to_docx(source: Path, target: Path) -> None:
    paragraphs = _read_text(source).splitlines()
    body_parts: list[str] = []
    for line in paragraphs:
        body_parts.append(
            '<w:p><w:r><w:t xml:space="preserve">'
            f"{_html_escape(line, quote=False)}</w:t></w:r></w:p>"
        )
    document = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<w:body>{''.join(body_parts)}</w:body></w:document>"
    )
    content_types = (
        _CONTENT_TYPES_RELS + '<Override PartName="/word/document.xml" '
        'ContentType="application/vnd.openxmlformats-officedocument.'
        'wordprocessingml.document.main+xml"/>' + "</Types>"
    )
    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/'
        'relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    document_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"/>'
    )
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", root_rels)
        archive.writestr("word/document.xml", document)
        archive.writestr("word/_rels/document.xml.rels", document_rels)


# --- images: PNG <-> BMP ----------------------------------------------------------


def _paeth(a: int, b: int, c: int) -> int:
    p = a + b - c
    pa, pb, pc = abs(p - a), abs(p - b), abs(p - c)
    if pa <= pb and pa <= pc:
        return a
    return b if pb <= pc else c


def _png_decode(data: bytes) -> tuple[int, int, list[list[tuple[int, int, int, int]]]]:
    """Decode a non-interlaced 8-bit PNG to (width, height, RGBA rows)."""
    if not data.startswith(b"\x89PNG\r\n\x1a\n"):
        raise NativeError("not a PNG file")
    position = 8
    width = height = 0
    color_type = 0
    palette: list[tuple[int, int, int]] = []
    idat = bytearray()
    while position < len(data):
        (length,) = struct.unpack(">I", data[position : position + 4])
        chunk_type = data[position + 4 : position + 8]
        payload = data[position + 8 : position + 8 + length]
        position += 12 + length
        if chunk_type == b"IHDR":
            width, height, depth, color_type, _compression, _filter, interlace = struct.unpack(
                ">IIBBBBB", payload
            )
            if depth != 8:
                raise NativeError("only 8-bit PNGs are supported")
            if interlace != 0:
                raise NativeError("interlaced PNGs are not supported")
            if color_type not in (0, 2, 3, 6):
                raise NativeError(f"unsupported PNG color type {color_type}")
        elif chunk_type == b"PLTE":
            palette = [
                (payload[i], payload[i + 1], payload[i + 2]) for i in range(0, len(payload), 3)
            ]
        elif chunk_type == b"IDAT":
            idat.extend(payload)
        elif chunk_type == b"IEND":
            break
    if width == 0 or height == 0:
        raise NativeError("invalid PNG header")
    channels = {0: 1, 2: 3, 3: 1, 6: 4}[color_type]
    raw = zlib.decompress(bytes(idat))
    stride = width * channels
    if len(raw) < (stride + 1) * height:
        raise NativeError("truncated PNG image data")
    rows_out: list[list[tuple[int, int, int, int]]] = []
    previous = bytearray(stride)
    offset = 0
    for _ in range(height):
        filter_type = raw[offset]
        offset += 1
        line = bytearray(raw[offset : offset + stride])
        offset += stride
        if filter_type == 1:
            for i in range(channels, stride):
                line[i] = (line[i] + line[i - channels]) & 0xFF
        elif filter_type == 2:
            for i in range(stride):
                line[i] = (line[i] + previous[i]) & 0xFF
        elif filter_type == 3:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                line[i] = (line[i] + ((left + previous[i]) >> 1)) & 0xFF
        elif filter_type == 4:
            for i in range(stride):
                left = line[i - channels] if i >= channels else 0
                up_left = previous[i - channels] if i >= channels else 0
                line[i] = (line[i] + _paeth(left, previous[i], up_left)) & 0xFF
        elif filter_type != 0:
            raise NativeError(f"unknown PNG filter {filter_type}")
        previous = line
        row: list[tuple[int, int, int, int]] = []
        for x in range(width):
            base = x * channels
            if color_type == 0:
                gray = line[base]
                row.append((gray, gray, gray, 255))
            elif color_type == 2:
                row.append((line[base], line[base + 1], line[base + 2], 255))
            elif color_type == 6:
                row.append((line[base], line[base + 1], line[base + 2], line[base + 3]))
            else:  # palette
                index = line[base]
                red, green, blue = palette[index] if index < len(palette) else (0, 0, 0)
                row.append((red, green, blue, 255))
        rows_out.append(row)
    return width, height, rows_out


def _png_chunk(chunk_type: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + chunk_type
        + payload
        + struct.pack(">I", zlib.crc32(chunk_type + payload) & 0xFFFFFFFF)
    )


def _png_encode(width: int, height: int, rows: list[list[tuple[int, int, int, int]]]) -> bytes:
    has_alpha = any(pixel[3] != 255 for row in rows for pixel in row)
    color_type = 6 if has_alpha else 2
    raw = bytearray()
    for row in rows:
        raw.append(0)  # filter: none
        for red, green, blue, alpha in row:
            raw.extend((red, green, blue))
            if has_alpha:
                raw.append(alpha)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, color_type, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(bytes(raw), 9))
        + _png_chunk(b"IEND", b"")
    )


def _png_to_bmp(source: Path, target: Path) -> None:
    width, height, rows = _png_decode(source.read_bytes())
    _write_bmp(target, width, height, rows)


def _bmp_to_png(source: Path, target: Path) -> None:
    width, height, rows = _bmp_decode(source.read_bytes())
    target.write_bytes(_png_encode(width, height, rows))


def _write_bmp(
    target: Path, width: int, height: int, rows: list[list[tuple[int, int, int, int]]]
) -> None:
    # 24-bit BGR, bottom-up, rows padded to 4 bytes; alpha flattened onto white.
    row_size = (width * 3 + 3) // 4 * 4
    pixel_data = bytearray()
    for y in range(height - 1, -1, -1):
        line = bytearray()
        for red, green, blue, alpha in rows[y]:
            if alpha < 255:
                red = red * alpha // 255 + 255 * (255 - alpha) // 255
                green = green * alpha // 255 + 255 * (255 - alpha) // 255
                blue = blue * alpha // 255 + 255 * (255 - alpha) // 255
            line.extend((blue, green, red))
        line.extend(b"\x00" * (row_size - width * 3))
        pixel_data.extend(line)
    header = struct.pack(
        "<2sIHHI",
        b"BM",
        14 + 40 + len(pixel_data),
        0,
        0,
        54,
    )
    info = struct.pack(
        "<IiiHHIIiiII",
        40,
        width,
        height,
        1,
        24,
        0,
        len(pixel_data),
        2835,
        2835,
        0,
        0,
    )
    target.write_bytes(header + info + bytes(pixel_data))


def _bmp_decode(data: bytes) -> tuple[int, int, list[list[tuple[int, int, int, int]]]]:
    if not data.startswith(b"BM"):
        raise NativeError("not a BMP file")
    (pixel_offset,) = struct.unpack("<I", data[10:14])
    header_size = struct.unpack("<I", data[14:18])[0]
    if header_size < 40:
        raise NativeError("only BITMAPINFOHEADER (40-byte) BMPs are supported")
    width, height_bits = struct.unpack("<ii", data[18:26])
    planes, bit_count = struct.unpack("<HH", data[26:30])
    compression = struct.unpack("<I", data[30:34])[0]
    if bit_count not in (24, 32) or compression != 0:
        raise NativeError("only uncompressed 24/32-bit BMPs are supported")
    height = abs(height_bits)
    top_down = height_bits < 0
    channels = 3 if bit_count == 24 else 4
    row_size = (width * channels + 3) // 4 * 4
    rows: list[list[tuple[int, int, int, int]]] = [[] for _ in range(height)]
    for y in range(height):
        source_y = y if top_down else height - 1 - y
        start = pixel_offset + source_y * row_size
        line: list[tuple[int, int, int, int]] = []
        for x in range(width):
            base = start + x * channels
            if channels == 3:
                blue, green, red = data[base], data[base + 1], data[base + 2]
                line.append((red, green, blue, 255))
            else:
                blue, green, red, alpha = (
                    data[base],
                    data[base + 1],
                    data[base + 2],
                    data[base + 3],
                )
                line.append((red, green, blue, alpha))
        rows[y] = line
    return width, height, rows


# --- registry --------------------------------------------------------------------

_CONVERTERS: dict[tuple[str, str], Callable[[Path, Path], None]] = {
    ("txt", "html"): lambda s, t: _write_text(t, _txt_to_html(_read_text(s))),
    ("html", "txt"): lambda s, t: _write_text(t, _html_to_txt(_read_text(s))),
    ("md", "html"): lambda s, t: _write_text(t, _md_to_html(_read_text(s))),
    ("md", "txt"): lambda s, t: _write_text(t, _md_to_txt(_read_text(s))),
    ("txt", "md"): lambda s, t: _write_text(t, _txt_to_md(_read_text(s))),
    ("csv", "json"): _csv_to_json,
    ("json", "csv"): _json_to_csv,
    ("csv", "tsv"): _csv_to_tsv,
    ("tsv", "csv"): _tsv_to_csv,
    ("csv", "xml"): _csv_to_xml,
    ("xlsx", "csv"): _xlsx_to_csv,
    ("docx", "txt"): _docx_to_txt,
    ("docx", "md"): _docx_to_md,
    ("docx", "html"): _docx_to_html,
    ("pptx", "txt"): _pptx_to_txt,
    ("csv", "xlsx"): _csv_to_xlsx,
    ("txt", "docx"): _txt_to_docx,
    ("png", "bmp"): _png_to_bmp,
    ("bmp", "png"): _bmp_to_png,
}


def has(source_ext: str, target_ext: str) -> bool:
    """Whether a built-in conversion exists for the pair."""
    return (_norm(source_ext), _norm(target_ext)) in _CONVERTERS


def native_pairs() -> list[tuple[str, str]]:
    return sorted(_CONVERTERS)


def native_convert(source: Path, target: Path, source_ext: str, target_ext: str) -> None:
    """Run a built-in conversion; raises NativeError on failure."""
    key = (_norm(source_ext), _norm(target_ext))
    converter = _CONVERTERS.get(key)
    if converter is None:
        raise NativeError(f"no built-in conversion for {source_ext} -> {target_ext}")
    try:
        converter(source, target)
    except NativeError:
        raise
    except Exception as exc:
        raise NativeError(
            f"built-in {source_ext} -> {target_ext} conversion failed: {exc}"
        ) from exc
