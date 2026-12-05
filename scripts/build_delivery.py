"""把 docs/DELIVERY.md 生成 DOCX 与打印用 HTML（同一份源，避免多份内容漂移）。

用法：
  python scripts/build_delivery.py
然后按脚本打印的命令，用 Chrome headless 把 HTML 打成 PDF。
"""
from __future__ import annotations

import html
import re
from pathlib import Path
from typing import Any

from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SRC = DOCS / "DELIVERY.md"
INK = RGBColor(0x24, 0x1F, 0x1B)
MUTED = RGBColor(0x6F, 0x66, 0x5E)
ACCENT = RGBColor(0xA8, 0x49, 0x2F)
CREAM = RGBColor(0xFF, 0xF7, 0xF2)
BODY_FONT = "PingFang SC"
HEAD_FONT = "Songti SC"


# ---------------- Markdown 解析 ----------------


def parse_md(text: str) -> list[dict[str, Any]]:
    blocks: list[dict[str, Any]] = []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()
        if not stripped:
            i += 1
            continue
        if stripped.startswith("```"):
            i += 1
            code: list[str] = []
            while i < len(lines) and not lines[i].strip().startswith("```"):
                code.append(lines[i])
                i += 1
            i += 1
            blocks.append({"type": "code", "text": "\n".join(code)})
            continue
        if stripped.startswith("|"):
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-{3,}:?", c) for c in cells if c):
                    rows.append(cells)
                i += 1
            if rows:
                blocks.append({"type": "table", "head": rows[0], "rows": rows[1:]})
            continue
        if stripped.startswith("!["):
            match = re.match(r"!\[(.*?)\]\((.*?)\)", stripped)
            if match:
                blocks.append({"type": "image", "alt": match.group(1), "src": match.group(2)})
            i += 1
            continue
        if stripped.startswith("#"):
            level = len(stripped) - len(stripped.lstrip("#"))
            blocks.append({"type": "heading", "level": min(level, 3), "text": stripped[level:].strip()})
            i += 1
            continue
        if stripped.startswith(">"):
            quote: list[str] = []
            while i < len(lines) and lines[i].strip().startswith(">"):
                quote.append(lines[i].strip()[1:].strip())
                i += 1
            blocks.append({"type": "quote", "text": " ".join(quote)})
            continue
        if stripped.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i].strip().startswith("- "):
                items.append(lines[i].strip()[2:])
                i += 1
            blocks.append({"type": "bullets", "items": items})
            continue
        if re.match(r"^\d+\.\s", stripped):
            items = []
            while i < len(lines) and re.match(r"^\d+\.\s", lines[i].strip()):
                items.append(re.sub(r"^\d+\.\s", "", lines[i].strip()))
                i += 1
            blocks.append({"type": "numbers", "items": items})
            continue
        para: list[str] = []
        while i < len(lines) and lines[i].strip() and not re.match(
            r"^(#{1,3}\s|[-]\s|\d+\.\s|\||>|!\[|```)", lines[i].strip()
        ):
            para.append(lines[i].strip())
            i += 1
        blocks.append({"type": "p", "text": " ".join(para)})
    return blocks


# ---------------- DOCX ----------------


def set_run_font(run, *, name: str, size: float, color: RGBColor = INK, bold: bool = False) -> None:
    run.font.name = name
    run.font.size = Pt(size)
    run.font.color.rgb = color
    run.bold = bold
    run._element.rPr.rFonts.set(qn("w:eastAsia"), name)


def add_inline(paragraph, text: str, *, size: float, color: RGBColor = INK, font: str = BODY_FONT) -> None:
    for part in re.split(r"(\*\*.*?\*\*|`.*?`)", text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**"):
            run = paragraph.add_run(part[2:-2])
            set_run_font(run, name=font, size=size, color=color, bold=True)
        elif part.startswith("`") and part.endswith("`"):
            run = paragraph.add_run(part[1:-1])
            set_run_font(run, name="Menlo", size=size - 0.8, color=ACCENT)
        else:
            run = paragraph.add_run(part)
            set_run_font(run, name=font, size=size, color=color)


def shade(cell, hex_fill: str) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def cell_margins(cell, top: int = 90, bottom: int = 90) -> None:
    tc_pr = cell._tc.get_or_add_tcPr()
    mar = OxmlElement("w:tcMar")
    for key, value in (("top", top), ("bottom", bottom)):
        node = OxmlElement(f"w:{key}")
        node.set(qn("w:w"), str(value))
        node.set(qn("w:type"), "dxa")
        mar.append(node)
    tc_pr.append(mar)


def image_path(block: dict[str, Any]) -> Path:
    return (SRC.parent / block["src"]).resolve()


def add_docx_image(doc, block: dict[str, Any], width_cm: float) -> None:
    p = doc.add_paragraph()
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    p.paragraph_format.space_after = Pt(0)
    p.add_run().add_picture(str(image_path(block)), width=Cm(width_cm))
    caption = doc.add_paragraph()
    caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
    caption.paragraph_format.space_after = Pt(10)
    add_inline(caption, block["alt"], size=8.5, color=MUTED)


def add_docx_pair(doc, left: dict[str, Any], right: dict[str, Any]) -> None:
    table = doc.add_table(rows=1, cols=2)
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    specs = ((left, 10.4), (right, 5.0))
    for index, (block, width) in enumerate(specs):
        cell = table.rows[0].cells[index]
        cell.width = Cm(width)
        paragraph = cell.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.space_after = Pt(2)
        paragraph.add_run().add_picture(str(image_path(block)), width=Cm(width - 0.4))
        caption = cell.add_paragraph()
        caption.alignment = WD_ALIGN_PARAGRAPH.CENTER
        add_inline(caption, block["alt"], size=8.5, color=MUTED)
    doc.add_paragraph().paragraph_format.space_after = Pt(4)


def table_widths(ncols: int) -> list[float]:
    content = 16.6
    if ncols == 3:
        return [4.6, 3.4, 8.6]
    if ncols == 2:
        return [5.0, 11.6]
    return [content / ncols] * ncols


def fix_table_layout(table, ncols: int) -> None:
    widths = table_widths(ncols)
    table.autofit = False
    table.allow_autofit = False
    tbl_pr = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    tbl_pr.append(layout)
    for index, width in enumerate(widths):
        table.columns[index].width = Cm(width)
    for row in table.rows:
        for index, cell in enumerate(row.cells):
            cell.width = Cm(widths[index])


def build_docx(blocks: list[dict[str, Any]], out: Path) -> None:
    doc = Document()
    section = doc.sections[0]
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(2.2)
    section.bottom_margin = Cm(2.0)
    section.left_margin = Cm(2.2)
    section.right_margin = Cm(2.2)

    normal = doc.styles["Normal"]
    normal.font.name = BODY_FONT
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = INK
    normal.paragraph_format.line_spacing = 1.5
    normal.paragraph_format.space_after = Pt(7)
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), BODY_FONT)

    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
    run = footer.add_run("HairMuse 0.1.0 · 交付说明")
    set_run_font(run, name=BODY_FONT, size=8.5, color=MUTED)

    index = 0
    while index < len(blocks):
        block = blocks[index]
        kind = block["type"]
        if kind == "heading":
            level = block["level"]
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(0 if level == 1 else 16)
            p.paragraph_format.space_after = Pt(6 if level == 1 else 4)
            p.paragraph_format.keep_with_next = True
            py = p.add_run(block["text"])
            if level == 1:
                set_run_font(py, name=HEAD_FONT, size=21, color=INK, bold=True)
            elif level == 2:
                set_run_font(py, name=HEAD_FONT, size=14, color=ACCENT, bold=True)
            else:
                set_run_font(py, name=BODY_FONT, size=11.5, color=INK, bold=True)
        elif kind == "p":
            add_inline(doc.add_paragraph(), block["text"], size=10.5)
        elif kind == "quote":
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.5)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(10)
            pPr = p._p.get_or_add_pPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:fill"), "FAF6F1")
            pPr.append(shd)
            add_inline(p, block["text"], size=10, color=MUTED)
        elif kind == "bullets":
            for item in block["items"]:
                p = doc.add_paragraph(style="List Bullet")
                p.paragraph_format.line_spacing = 1.45
                p.paragraph_format.space_after = Pt(3)
                add_inline(p, item, size=10.5)
        elif kind == "numbers":
            for number, item in enumerate(block["items"], 1):
                p = doc.add_paragraph()
                p.paragraph_format.left_indent = Cm(0.45)
                p.paragraph_format.first_line_indent = Cm(-0.45)
                p.paragraph_format.space_after = Pt(5)
                add_inline(p, f"{number}. {item}", size=10.5)
        elif kind == "code":
            p = doc.add_paragraph()
            p.paragraph_format.left_indent = Cm(0.35)
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.space_after = Pt(10)
            pPr = p._p.get_or_add_pPr()
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:fill"), "F4EFE7")
            pPr.append(shd)
            code_run = p.add_run(block["text"])
            set_run_font(code_run, name="Menlo", size=9, color=INK)
        elif kind == "table":
            head = block["head"]
            table = doc.add_table(rows=1, cols=len(head))
            table.style = "Table Grid"
            table.alignment = WD_TABLE_ALIGNMENT.CENTER
            table.autofit = True
            for idx, text in enumerate(head):
                cell = table.rows[0].cells[idx]
                cell.text = ""
                shade(cell, "A8492F")
                cell_margins(cell)
                p = cell.paragraphs[0]
                p.paragraph_format.space_after = Pt(0)
                add_inline(p, text, size=9.5, color=CREAM)
                for run in p.runs:
                    run.bold = True
            for row_index, row in enumerate(block["rows"]):
                cells = table.add_row().cells
                for idx, text in enumerate(row):
                    cell = cells[idx]
                    cell.text = ""
                    cell_margins(cell)
                    if row_index % 2 == 1:
                        shade(cell, "FAF6F1")
                    p = cell.paragraphs[0]
                    p.paragraph_format.space_after = Pt(0)
                    p.paragraph_format.line_spacing = 1.3
                    add_inline(p, text, size=9.5)
            fix_table_layout(table, len(head))
            doc.add_paragraph().paragraph_format.space_after = Pt(2)
        elif kind == "image":
            if index + 1 < len(blocks) and blocks[index + 1]["type"] == "image":
                add_docx_pair(doc, block, blocks[index + 1])
                index += 1
            else:
                add_docx_image(doc, block, 12.0)
        index += 1
    doc.save(out)


# ---------------- HTML for print ----------------


def inline_html(text: str) -> str:
    safe = html.escape(text)
    safe = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", safe)
    safe = re.sub(r"`(.+?)`", r"<code>\1</code>", safe)
    return safe


def figure(block: dict[str, Any], extra_class: str = "") -> str:
    path = image_path(block)
    cls = "mobile" if "mobile" in path.name else "desktop"
    return (
        f'<figure class="{cls} {extra_class}">'
        f'<img src="{path.as_uri()}" alt="{html.escape(block["alt"])}">'
        f'<figcaption>{html.escape(block["alt"])}</figcaption></figure>'
    )


def build_html(blocks: list[dict[str, Any]], out: Path) -> None:
    body: list[str] = []
    index = 0
    while index < len(blocks):
        block = blocks[index]
        kind = block["type"]
        if kind == "heading":
            level = block["level"]
            body.append(f"<h{level}>{inline_html(block['text'])}</h{level}>")
        elif kind == "p":
            body.append(f"<p>{inline_html(block['text'])}</p>")
        elif kind == "quote":
            body.append(f"<blockquote>{inline_html(block['text'])}</blockquote>")
        elif kind == "bullets":
            body.append("<ul>" + "".join(f"<li>{inline_html(i)}</li>" for i in block["items"]) + "</ul>")
        elif kind == "numbers":
            body.append("<ol>" + "".join(f"<li>{inline_html(i)}</li>" for i in block["items"]) + "</ol>")
        elif kind == "code":
            body.append(f"<pre><code>{html.escape(block['text'])}</code></pre>")
        elif kind == "table":
            head = "".join(f"<th>{inline_html(c)}</th>" for c in block["head"])
            rows = "".join(
                "<tr>" + "".join(f"<td>{inline_html(c)}</td>" for c in row) + "</tr>"
                for row in block["rows"]
            )
            body.append(f"<table><thead><tr>{head}</tr></thead><tbody>{rows}</tbody></table>")
        elif kind == "image":
            if index + 1 < len(blocks) and blocks[index + 1]["type"] == "image":
                body.append(
                    '<div class="shot-pair">'
                    + figure(block)
                    + figure(blocks[index + 1])
                    + "</div>"
                )
                index += 1
            else:
                body.append(figure(block))
        index += 1

    styles = """
@page { size: A4; margin: 18mm 18mm 16mm; }
* { box-sizing: border-box; }
body {
  margin: 0; color: #241f1b; background: #fff;
  font-family: -apple-system, "PingFang SC", "Noto Sans SC", sans-serif;
  font-size: 10.5pt; line-height: 1.62;
}
h1, h2, h3 { font-family: "Songti SC", "Noto Serif SC", Georgia, serif; }
h1 { font-size: 24pt; margin: 0 0 6pt; letter-spacing: .01em; }
h2 {
  font-size: 14pt; color: #a8492f; margin: 18pt 0 7pt;
  border-top: 1px solid #e6dbcd; padding-top: 9pt;
  break-after: avoid-page; page-break-after: avoid;
}
h3 { font-size: 11.5pt; margin: 13pt 0 5pt; break-after: avoid-page; }
p { margin: 0 0 8pt; }
p, li { orphans: 2; widows: 2; }
blockquote {
  margin: 4pt 0 12pt; padding: 8pt 12pt; color: #6f665e; background: #faf6f1;
  border-left: 3px solid #a8492f; font-size: 10pt;
}
ul, ol { margin: 0 0 10pt; padding-left: 18pt; }
li { margin: 3pt 0; }
strong { font-weight: 600; }
code { font-family: Menlo, monospace; font-size: 9pt; color: #a8492f; }
pre {
  background: #f4efe7; border-radius: 6pt; padding: 10pt 12pt; margin: 6pt 0 12pt;
  white-space: pre-wrap; break-inside: avoid;
}
pre code { color: #241f1b; font-size: 8.8pt; line-height: 1.55; }
table { width: 100%; border-collapse: collapse; margin: 6pt 0 14pt; break-inside: avoid; font-size: 9.2pt; }
th { background: #a8492f; color: #fff7f2; text-align: left; padding: 6pt 8pt; font-weight: 600; }
td { border-bottom: 1px solid #e6dbcd; padding: 6pt 8pt; vertical-align: top; }
tr:nth-child(even) td { background: #faf6f1; }
figure { margin: 6pt 0 12pt; break-inside: avoid; text-align: center; }
figure img { max-width: 100%; border: 1px solid #e6dbcd; border-radius: 6pt; }
figure.desktop img { width: 100%; }
figure.mobile { width: 44%; margin-left: auto; margin-right: auto; }
figure.mobile img { width: 100%; }
figcaption { font-size: 8pt; color: #6f665e; margin-top: 4pt; }
.shot-pair { display: flex; gap: 10pt; align-items: flex-start; margin: 6pt 0 12pt; break-inside: avoid; }
.shot-pair figure { margin: 0; }
.shot-pair .desktop { flex: 1.95; }
.shot-pair .mobile { flex: 1; width: auto; margin: 0; }
.shot-pair img { width: 100%; }
"""
    doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>HairMuse 发型参谋 · 交付说明</title>
<style>{styles}</style></head>
<body>{''.join(body)}</body></html>"""
    out.write_text(doc, encoding="utf-8")


def main() -> None:
    blocks = parse_md(SRC.read_text(encoding="utf-8"))
    docx_path = DOCS / "HairMuse-交付说明.docx"
    html_path = DOCS / ".delivery.build.html"
    build_docx(blocks, docx_path)
    build_html(blocks, html_path)
    print(f"DOCX: {docx_path}")
    print(f"HTML: {html_path}")
    print("PDF 命令：")
    print(
        '"<Chrome>" --headless=new --disable-gpu --no-pdf-header-footer '
        f'--print-to-pdf="{DOCS / "HairMuse-交付说明.pdf"}" "{html_path.as_uri()}"'
    )


if __name__ == "__main__":
    main()
