from __future__ import annotations

import io
import hashlib
import os
import re
import tempfile
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from docx.opc.oxml import serialize_part_xml
from docx.oxml import parse_xml
from docx.oxml.ns import qn
from lxml import etree

from .disclosure.validation import LEGACY_SECTION_TITLES, SECTION_TITLES, chapter_heading
from .settings import limited_stem


DOCUMENT_PART = "word/document.xml"
MAX_BATCH_CHARS = 3600
MAX_BATCH_PARAGRAPHS = 12
TECHNICAL_TOKENS = re.compile(
    r"(?:[<>≤≥≦≧≈=+＋−-]\s*)?[\d]+(?:[.．,，](?=\d)\d+)*"
    r"|[零〇一二两三四五六七八九十百千万亿]+(?=毫秒|微秒|秒|次|步|倍|个|路|级|组|点|位|项|通道|百分之)"
    r"|(?:图|表|式|步骤|第)\s*[零〇一二两三四五六七八九十百千万亿]+"
    r"|[A-Za-z_][A-Za-z0-9_]*(?:[./-][A-Za-z0-9_]+)*|[\u0370-\u03ff]"
    r"|百分之|万分之|摄氏度|华氏度|毫秒|微秒|纳秒|分钟|毫伏|千伏|毫安|千安"
    r"|微米|纳米|毫米|厘米|千米|千克|千帕|兆帕|千瓦|兆瓦|赫兹|兆赫|千赫|转每分"
    r"|牛顿(?:米|·米)?|[秒米伏安瓦帕欧](?=[/²³，。、；）\s]|$)|[%％‰℃℉°μµΩ·×÷<>≤≥≦≧≈±=]"
)
LITERAL_LINK_OR_CODE = re.compile(r"https?://|ftp://|www\.|`|\]\(|[A-Za-z]:\\|\\\\", re.I)
INVALID_PARAGRAPH_TEXT = re.compile(r"[\x00-\x1f\x7f\x85\u2028\u2029\ud800-\udfff\ufffe\uffff]")


class PolishError(ValueError):
    """A polishing failure with a message suitable for the user interface."""


@dataclass(frozen=True)
class PolishResult:
    output: Path
    changed: int
    rejected: int
    eligible: int


@dataclass(frozen=True)
class EditableParagraph:
    number: int
    node: etree._Element

    @property
    def text(self) -> str:
        return self.node.text or ""


def _read_snapshot(source: Path) -> bytes:
    if source.suffix.lower() != ".docx" or not source.is_file():
        raise PolishError("请选择一份存在的技术交底书 DOCX。")
    return source.read_bytes()


def _open_archive(snapshot: bytes) -> ZipFile:
    try:
        return ZipFile(io.BytesIO(snapshot))
    except BadZipFile as exc:
        raise PolishError("无法读取技术交底书 DOCX，请检查文件是否完整。") from exc


def _read_document(archive: ZipFile):
    try:
        document = parse_xml(archive.read(DOCUMENT_PART))
    except (BadZipFile, etree.XMLSyntaxError, KeyError) as exc:
        raise PolishError("无法读取技术交底书 DOCX，请检查文件是否完整。") from exc
    if document.tag != qn("w:document") or document.body is None:
        raise PolishError("DOCX 缺少有效的 Word 正文。")
    return document


def extract_polish_batches(source: Path) -> dict:
    snapshot = _read_snapshot(source)
    with _open_archive(snapshot) as archive:
        document = _read_document(archive)
        batches = [
            {"chapter": chapter, "paragraphs": [{"id": item.number, "text": item.text} for item in items]}
            for chapter, items in _document_batches(document.body.p_lst)
        ]
    return {"sha256": hashlib.sha256(snapshot).hexdigest(), "batches": batches}


def apply_polish_batches(source: Path, payload: dict, output_dir: Path | None = None) -> PolishResult:
    source = source.absolute()
    snapshot = _read_snapshot(source)
    if (not isinstance(payload, dict) or set(payload) != {"sha256", "batches"}
            or not isinstance(payload["batches"], list)):
        raise PolishError("润色 JSON 需要 sha256 和 batches 字段。")
    if payload["sha256"] != hashlib.sha256(snapshot).hexdigest():
        raise PolishError("原稿已发生变化，请重新提取段落。")
    archive = _open_archive(snapshot)
    with archive:
        document = _read_document(archive)
        batches = list(_document_batches(document.body.p_lst))
        if len(payload["batches"]) != len(batches):
            raise PolishError("润色 JSON 批次数和原稿不一致。")
        changed = rejected = eligible = 0
        for (chapter, paragraphs), edited in zip(batches, payload["batches"]):
            if not isinstance(edited, dict) or set(edited) != {"chapter", "paragraphs"} or edited["chapter"] != chapter:
                raise PolishError(f"润色批次的章节与原稿不一致，预期为 {chapter}。")
            edits = _parse_edits(edited["paragraphs"], {item.number for item in paragraphs})
            eligible += len(paragraphs)
            for paragraph in paragraphs:
                candidate = edits[paragraph.number]
                if not _safe_edit(paragraph.text, candidate):
                    rejected += 1
                elif candidate != paragraph.text:
                    paragraph.node.text = candidate
                    changed += 1
        output = _save_copy(source, snapshot, archive, document if changed else None, output_dir or source.parent)
    return PolishResult(output, changed, rejected, eligible)


def _document_batches(paragraphs: list) -> Iterator[tuple[str, list[EditableParagraph]]]:
    labels = [paragraph.text.strip() for paragraph in paragraphs]
    if labels[:1] in (["研发技术交底书"], ["研发技术交底书（审阅稿）"]):
        chapters = [f"{number}、{title}" for number, title in LEGACY_SECTION_TITLES.items()]
        headings = [(index, label) for index, label in enumerate(labels) if label in chapters]
        if [label for _, label in headings] != chapters or "摘要" not in labels[2:headings[0][0]]:
            raise PolishError("交底书章节不完整，请选择本工具生成的 Word 交底书。")
        headings.insert(0, (labels.index("摘要", 2), "摘要"))
    elif len(labels) >= 4 and labels[0] and labels[1] == "摘要" and labels[3] == "发明内容":
        headings = [(1, "摘要"), (3, "发明内容")]
    elif len(labels) >= 4 and labels[0] and labels[1] == "摘要":
        chapters = [chapter_heading(number, title) for number, title in SECTION_TITLES.items()]
        headings = [(index, label) for index, label in enumerate(labels) if index >= 3 and label in chapters]
        if [label for _, label in headings] != chapters:
            raise PolishError("交底书章节不完整，请选择本工具生成的 Word 交底书。")
        headings.insert(0, (1, "摘要"))
    else:
        raise PolishError("无法识别交底书结构，请选择本工具生成的技术交底书 DOCX。")

    ends = [index for index, _ in headings[1:]] + [len(paragraphs)]
    for (heading_index, chapter), end in zip(headings, ends):
        batch = []
        size = 0
        for index in range(heading_index + 1, end):
            node = _editable_text(paragraphs[index])
            if node is None:
                continue
            length = len(node.text)
            if batch and (size + length > MAX_BATCH_CHARS or len(batch) == MAX_BATCH_PARAGRAPHS):
                yield chapter, batch
                batch = []
                size = 0
            batch.append(EditableParagraph(index + 1, node))
            size += length
        if batch:
            yield chapter, batch


def _editable_text(paragraph: etree._Element) -> etree._Element | None:
    # The disclosure exporter justifies prose and gives headings and captions
    # separate formatting. Leave mixed content and formatted lists intact.
    if paragraph.xpath("./w:pPr/w:jc/@w:val") != ["both"]:
        return None
    if paragraph.xpath("./w:pPr/w:outlineLvl | ./w:pPr/w:numPr | ./w:pPr/w:pStyle"):
        return None
    if any(child.tag not in {qn("w:pPr"), qn("w:r")} for child in paragraph):
        return None
    runs = paragraph.findall(qn("w:r"))
    if len(runs) != 1 or any(child.tag not in {qn("w:rPr"), qn("w:t")} for child in runs[0]):
        return None
    nodes = runs[0].findall(qn("w:t"))
    if len(nodes) != 1 or not (nodes[0].text or "").strip():
        return None
    if LITERAL_LINK_OR_CODE.search(nodes[0].text):
        return None
    following = paragraph.getnext()
    if following is not None and following.tag == qn("w:p"):
        if following.xpath("./m:oMath | ./m:oMathPara") or following.text.startswith(
            ("原始公式表达：", "原始公式表达（需人工复核）：")
        ):
            return None
    return nodes[0]


def _parse_edits(items, expected: set[int]) -> dict[int, str]:
    if not isinstance(items, list):
        raise PolishError("润色批次的 paragraphs 必须为数组。")
    edits = {}
    for item in items:
        if not isinstance(item, dict) or set(item) != {"id", "text"}:
            raise PolishError("润色段落需要 id 和 text 字段。")
        number, text = item["id"], item["text"]
        if type(number) is not int or number not in expected or number in edits or not isinstance(text, str):
            raise PolishError("润色段落编号无效、重复或正文类型不匹配。")
        edits[number] = text
    if list(edits) != sorted(expected):
        raise PolishError("润色段落编号缺失或顺序与原稿不一致。")
    return edits


def _safe_edit(original: str, candidate: str) -> bool:
    if not candidate.strip() or INVALID_PARAGRAPH_TEXT.search(candidate):
        return False
    if candidate != original and candidate != candidate.strip():
        return False
    if LITERAL_LINK_OR_CODE.search(candidate):
        return False
    return TECHNICAL_TOKENS.findall(original) == TECHNICAL_TOKENS.findall(candidate)


def _save_copy(
    source: Path, snapshot: bytes, archive: ZipFile, document: etree._Element | None, output_dir: Path
) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output_dir, prefix=".polish-", suffix=".tmp", delete=False) as handle:
        temporary = Path(handle.name)
        try:
            if document is None:
                handle.write(snapshot)
            else:
                with ZipFile(handle, "w") as output:
                    output.comment = archive.comment
                    for member in archive.infolist():
                        data = serialize_part_xml(document) if member.filename == DOCUMENT_PART else archive.read(member)
                        output.writestr(member, data)
            handle.close()
            serial = 1
            while True:
                suffix = f"_{serial}" if serial > 1 else ""
                target = output_dir / f"{limited_stem(source.stem)}_润色版{suffix}.docx"
                try:
                    if os.name == "nt":
                        temporary.rename(target)
                    else:
                        os.link(temporary, target)
                except FileExistsError:
                    serial += 1
                else:
                    return target
        finally:
            handle.close()
            temporary.unlink(missing_ok=True)
