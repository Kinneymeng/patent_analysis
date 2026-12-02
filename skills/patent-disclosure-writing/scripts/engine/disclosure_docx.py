from __future__ import annotations

from pathlib import Path

from docx import Document
from docx.document import Document as DocumentType
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Mm, Pt, RGBColor
from PIL import Image

from .settings import ASSETS
from .disclosure.math_to_omml import latex_to_omml_with_fallback
from .disclosure.models import TechnicalDisclosure
from .disclosure.validation import SECTION_TITLES, chapter_heading, subsections_around_artifacts


DISCLOSURE_FONT = "宋体"
DISCLOSURE_FONT_SIZE = Pt(14)
TABLE_FONT_SIZE = Pt(10.5)
LINE_SPACING_VALUE = "360"


def build_style_template() -> DocumentType:
    document = Document()
    section = document.sections[0]
    section.page_width = Mm(210)
    section.page_height = Mm(297)
    section.top_margin = Mm(25.4)
    section.right_margin = Mm(25.4)
    section.bottom_margin = Mm(25.4)
    section.left_margin = Mm(25.4)
    normal = document.styles["Normal"]
    normal.font.name = DISCLOSURE_FONT
    normal.font.size = DISCLOSURE_FONT_SIZE
    _set_rfonts(normal.element.get_or_add_rPr())
    return document


def build_technical_disclosure_document(disclosure: TechnicalDisclosure) -> DocumentType:
    document = Document(ASSETS / "disclosure.docx")
    _add_structured_disclosure(document, disclosure)
    return document


def _add_structured_disclosure(document: DocumentType, disclosure: TechnicalDisclosure) -> None:
    title_properties = document.styles["Title"].element.get_or_add_pPr()
    border = title_properties.find(qn("w:pBdr"))
    if border is not None:
        title_properties.remove(border)
    _add_manuscript_paragraph(document, disclosure.title, style="Title", center=True)
    _add_manuscript_paragraph(document, "摘要", style="Subtitle")
    _add_manuscript_paragraph(document, disclosure.abstract)
    for section in disclosure.sections:
        _add_manuscript_paragraph(document, chapter_heading(section.number, section.title), style="Heading 1")
        for text in section.paragraphs:
            _add_manuscript_paragraph(document, text)
        before, after = subsections_around_artifacts(section)
        _add_manuscript_subsections(document, before)
        for diagram in (item for item in disclosure.diagrams if item.section_number == section.number):
            if diagram.image_path is None and disclosure.review_items:
                continue
            if diagram.image_path is None or not diagram.image_path.is_file():
                raise ValueError(f"图示尚未成功生成：{diagram.title}")
            paragraph = document.add_paragraph()
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            with Image.open(diagram.image_path) as picture:
                width, height = picture.size
            paragraph.add_run().add_picture(str(diagram.image_path), width=Mm(min(150, 120 * width / height)))
            _set_paragraph_spacing(paragraph)
            paragraph.paragraph_format.keep_with_next = True
            _add_manuscript_paragraph(document, diagram.title, center=True)
        for formula in (item for item in disclosure.formulas if item.section_number == section.number):
            _add_manuscript_paragraph(document, formula.description)
            rendered_formula = latex_to_omml_with_fallback(formula.latex, display=True)
            if rendered_formula.element is not None:
                paragraph = document.add_paragraph()
                paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
                paragraph._element.append(rendered_formula.element)
                _set_paragraph_spacing(paragraph)
                paragraph.paragraph_format.keep_with_next = True
            else:
                _add_manuscript_paragraph(document, f"原始公式表达：{rendered_formula.text}", center=True)
            _add_manuscript_paragraph(document, formula.label, center=True)
        for table in (item for item in disclosure.tables if item.section_number == section.number):
            caption = _add_manuscript_paragraph(document, table.title, center=True)
            caption.paragraph_format.keep_with_next = True
            word_table = document.add_table(rows=1, cols=len(table.headers))
            word_table.style = "Table Grid"
            for index, value in enumerate(table.headers):
                _set_cell_text(word_table.rows[0].cells[index], value, bold=True)
            for values in table.rows:
                cells = word_table.add_row().cells
                for index, value in enumerate(values):
                    _set_cell_text(cells[index], value)
        _add_manuscript_subsections(document, after)


def _add_manuscript_subsections(document, subsections) -> None:
    for subsection in subsections:
        _add_manuscript_paragraph(document, f"{subsection.number} {subsection.title}", style="Heading 2")
        for text in subsection.paragraphs:
            _add_manuscript_paragraph(document, text)


def _subsection_texts(subsections):
    for subsection in subsections:
        yield f"{subsection.number} {subsection.title}"
        yield from subsection.paragraphs


def _add_manuscript_paragraph(document: DocumentType, text: str, *, style: str | None = None, center: bool = False):
    paragraph = document.add_paragraph(style=style)
    formatting = paragraph.paragraph_format
    formatting.line_spacing = 1.15
    formatting.space_before = Pt({"Title": 30, "Heading 1": 18, "Heading 2": 12}.get(style, 0))
    formatting.space_after = Pt({"Title": 24, "Heading 1": 12, "Heading 2": 9}.get(style, 6))
    formatting.keep_with_next = style is not None
    if center:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    elif style:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.LEFT
    else:
        paragraph.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        formatting.first_line_indent = Pt(21)
    run = paragraph.add_run(text)
    run.bold = style is not None
    run.italic = False
    run.font.color.rgb = RGBColor(0, 0, 0)
    run.font.name = "SimHei" if style else "SimSun"
    run.font.size = Pt({"Title": 18, "Heading 1": 16, "Heading 2": 14, "Subtitle": 14}.get(style, 10.5))
    _set_rfonts(run._element.get_or_add_rPr(), run.font.name)
    return paragraph


def _set_paragraph_spacing(paragraph) -> None:
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.5


def _set_cell_text(cell, text: str, *, bold: bool = False) -> None:
    cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
    paragraph = cell.paragraphs[0]
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    _set_paragraph_spacing(paragraph)
    paragraph.clear()
    run = paragraph.add_run(text)
    run.bold = bold
    run.font.name = DISCLOSURE_FONT
    run.font.size = TABLE_FONT_SIZE
    _set_rfonts(run._element.get_or_add_rPr())


def validate_technical_disclosure_docx(path: Path, expected: TechnicalDisclosure) -> None:
    document = Document(path)
    _validate_page(document)
    expected_headings = [chapter_heading(number, title) for number, title in SECTION_TITLES.items()]
    actual_headings = [p.text for p in document.paragraphs if p.style.name == "Heading 1"]
    if actual_headings != expected_headings or document.paragraphs[0].style.name != "Title":
        raise ValueError("技术交底书 DOCX 缺少四章标题样式")
    expected_texts = [expected.title, "摘要", expected.abstract]
    tables = []
    for section in expected.sections:
        expected_texts.append(chapter_heading(section.number, section.title))
        expected_texts.extend(section.paragraphs)
        before, after = subsections_around_artifacts(section)
        expected_texts.extend(_subsection_texts(before))
        expected_texts.extend(
            item.title for item in expected.diagrams
            if item.section_number == section.number and item.image_path is not None
        )
        for formula in (item for item in expected.formulas if item.section_number == section.number):
            expected_texts.append(formula.description)
            rendered_formula = latex_to_omml_with_fallback(formula.latex, display=True)
            if rendered_formula.element is None:
                expected_texts.append(
                    f"原始公式表达：{rendered_formula.text}"
                )
            expected_texts.append(formula.label)
        section_tables = [item for item in expected.tables if item.section_number == section.number]
        tables.extend(section_tables)
        expected_texts.extend(item.title for item in section_tables)
        expected_texts.extend(_subsection_texts(after))
    actual_texts = [paragraph.text for paragraph in document.paragraphs if paragraph.text]
    if actual_texts != expected_texts:
        raise ValueError("技术交底书 DOCX 的标题、正文、图题、公式或表题内容不一致")
    if len(document.inline_shapes) != sum(item.image_path is not None for item in expected.diagrams):
        raise ValueError("技术交底书 DOCX 的图示数量不匹配")
    if len(document.tables) != len(expected.tables):
        raise ValueError("技术交底书 DOCX 的参数表数量不匹配")
    for actual, table in zip(document.tables, tables):
        actual_rows = [[cell.text for cell in row.cells] for row in actual.rows]
        expected_rows = [list(table.headers), *[list(row) for row in table.rows]]
        if actual_rows != expected_rows:
            raise ValueError(f"技术交底书 DOCX 参数表内容不匹配：{table.title}")
    math_count = len(document.element.body.xpath(".//m:oMath"))
    raw_formula_count = sum(
        paragraph.text.startswith("原始公式表达：")
        for paragraph in document.paragraphs
    )
    if math_count + raw_formula_count < len(expected.formulas):
        raise ValueError("技术交底书 DOCX 的公式数量不匹配")


def _validate_page(document: DocumentType) -> None:
    section = document.sections[0]
    _require_near(section.page_width.mm, 210.0, "页面宽度")
    _require_near(section.page_height.mm, 297.0, "页面高度")
    for name, value in [("上边距", section.top_margin.mm), ("右边距", section.right_margin.mm), ("下边距", section.bottom_margin.mm), ("左边距", section.left_margin.mm)]:
        _require_near(value, 25.4, name)


def _set_rfonts(run_properties, font_name: str = DISCLOSURE_FONT) -> None:
    fonts = run_properties.get_or_add_rFonts()
    for attribute in ("ascii", "hAnsi", "eastAsia", "cs"):
        fonts.set(qn(f"w:{attribute}"), font_name)


def _require_near(actual: float, expected: float, name: str) -> None:
    if abs(actual - expected) > 0.2:
        raise ValueError(f"技术交底书 {name} 校验失败：{actual}")


__all__ = ["build_technical_disclosure_document", "validate_technical_disclosure_docx", "write_technical_disclosure"]
