from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree
from zipfile import ZipFile

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from PIL import Image

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from engine.disclosure import diagrams
from engine.disclosure.models import PriorArtResult, PriorArtStatus
from engine.disclosure_polish import apply_polish_batches, extract_polish_batches
from engine.export import export_disclosure
from engine.workflow import Work, read_json, start_work, write_json


IDEA = "传感器读数经采集模块生成采集帧，判别模块以有效位产生有效测量和状态标志，保持采样状态同步。"
ANSWERS = read_json(SKILL / "assets/stages.json")
BODY = [
    ("一", "技术领域", ["本方法属于采集系统中的测量有效性判断。"], []),
    ("二", "背景技术", ["只报告读数会让下游难以判断输入数据是否可用。"], []),
    ("三", "发明内容", [], ANSWERS["section"]["章节"]["小节"]),
    ("四", "具体实施方式", [
        "采集模块以传感器读数为输入，以采集帧为输出。",
        "判别模块在 S1 读取采集帧，S2 判断有效位，S3 输出有效测量与状态标志，保持采样状态同步。",
        "双路缺失是异常条件，输出无效状态。将单路断开并观察状态是可用的验证方法。",
    ], []),
]


def section_payload(index: int) -> dict:
    number, title, paragraphs, subsections = BODY[index]
    return {"章节": {"编号": number, "标题": title, "段落": paragraphs, "小节": subsections}}


class PortableSkillTest(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="disclosure-qa-"))

    def cli(self, *args, success: bool = True) -> dict:
        result = subprocess.run(
            [sys.executable, "-B", str(SKILL / "scripts/disclosure_tool.py"), *map(str, args)],
            cwd=self.root, capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
        return json.loads(result.stdout if success else result.stderr)

    def populate(self) -> Work:
        work = start_work(self.root, IDEA, None, [], False)
        work.save("candidates", copy.deepcopy(ANSWERS["candidates"]))
        work.save("plan", ANSWERS["plan"])
        for index in range(4):
            work.save(f"draft-{BODY[index][0]}", section_payload(index))
        work.save("artifacts", ANSWERS["artifacts"])
        for index in range(4):
            work.save(f"review-{BODY[index][0]}", section_payload(index))
        return work

    def test_three_source_modes_and_checkpoints(self):
        source = self.root / "项目"
        source.mkdir()
        output = source / "交底结果"
        (source / "设计.md").write_text("# 采集设计\n" + IDEA, encoding="utf-8")
        (source / "采集.py").write_text("def read():\n    return '有效位'\n", encoding="utf-8")
        (source / ".env").write_text("SYNTHETIC_DUMMY=abc", encoding="utf-8")
        (source / "坏文件.docx").write_bytes(b"not an office document")
        with ZipFile(source / "坏文件.pptx", mode="w") as archive:
            archive.writestr("unrelated.txt", "not an office document")
        (source / "坏文件.pdf").write_bytes(b"not a PDF")
        word = Document()
        word.add_heading("输入信号", level=1)
        word.add_paragraph("输出状态来自有效位。")
        word.save(source / "来源.docx")
        idea = self.cli("start", "--idea", IDEA, "--output-dir", output)
        project = self.cli("start", "--project-dir", source, "--output-dir", output)
        combined = self.cli("start", "--idea", IDEA, "--material-dir", source, "--output-dir", output)
        self.assertEqual(combined, self.cli("start", "--idea", IDEA, "--material-dir", source, "--output-dir", output))
        self.assertEqual(len({idea["work"], project["work"], combined["work"]}), 3)
        data = read_json(Path(combined["source"]))
        self.assertEqual(data["evidence"][0]["id"], "I1")
        self.assertTrue(any("代码行" in item["locator"] for item in data["evidence"]))
        self.assertTrue(any("输入信号" in item["locator"] for item in data["evidence"]))
        self.assertNotIn("SYNTHETIC_DUMMY", json.dumps(data, ensure_ascii=False))
        self.assertEqual(sum(item["status"] == "failed" for item in data["materials"]["documents"]), 3)
        result = self.cli("prior-art", "--work", combined["work"], "--term", "公开关键词", success=False)
        self.assertIn("未启用", result["error"])

        file = self.root / "answer.json"
        write_json(file, ANSWERS["candidates"])
        args = ("save", "--work", combined["work"])
        self.cli(*args, "--stage", "candidates", "--input", file)
        write_json(file, ANSWERS["plan"])
        self.cli(*args, "--stage", "plan", "--input", file)
        write_json(file, {"章节": {"编号": "一", "标题": "技术领域", "段落": [], "小节": []}})
        self.cli(*args, "--stage", "draft-一", "--input", file, success=False)
        self.assertEqual(self.cli("status", "--work", combined["work"])["next"], "draft-一")
        write_json(file, section_payload(0))
        self.cli(*args, "--stage", "draft-一", "--input", file)
        self.assertEqual(self.cli("status", "--work", combined["work"])["next"], "draft-二")
        revised = {**ANSWERS["plan"], "假设": ["采集帧提供逐路有效位。"]}
        write_json(file, revised)
        self.cli(*args, "--stage", "plan", "--input", file)
        self.assertEqual(self.cli("status", "--work", combined["work"])["next"], "draft-一")

    def test_explicit_search_failure_is_recorded_and_resumable(self):
        work = start_work(self.root, IDEA, None, [], True)
        work.save("candidates", copy.deepcopy(ANSWERS["candidates"]))
        work.save("plan", ANSWERS["plan"])
        result = PriorArtResult(PriorArtStatus.FAILED, keywords=("有效性判别",), message="模拟访问失败")
        with patch("engine.disclosure.prior_art.CnipaPriorArtSearcher.search", return_value=result) as search:
            first = work.search(["有效性判别"])
            second = work.search(["有效性判别"])
        self.assertEqual(first["prior_art"]["status"], second["prior_art"]["status"])
        self.assertEqual(second["next"], "draft-一")
        search.assert_called_once()

    def test_pillow_and_unrendered_review_keep_editable_sources(self):
        work = self.populate()
        with patch.object(diagrams, "drawio_renderer", side_effect=RuntimeError("test Draw.io unavailable")), \
             patch.object(diagrams, "drawio_runtime_path", return_value=self.root), \
             patch.object(diagrams, "_render_with_mermaid", side_effect=RuntimeError("test Mermaid unavailable")):
            result = export_disclosure(work)
            second = export_disclosure(work)
            with patch.object(diagrams, "_render_with_pillow", side_effect=RuntimeError("test PNG unavailable")):
                review = export_disclosure(work)
        self.assertTrue(Path(second["docx"]).stem.endswith("_2"))
        self.assertTrue(review["review_draft"])
        self.assertIn("_审阅稿", Path(review["docx"]).stem)
        self.assertEqual(len(list(Path(review["assets"]).glob("*.mmd"))), 2)
        self.assertEqual(len(list(Path(review["assets"]).glob("*.png"))), 0)
        self.assertIn("diagram-unrendered", [item["code"] for item in read_json(Path(review["diagnostics"]))["items"]])
        self.assertIn("pillow-fallback", [item["code"] for item in read_json(Path(result["diagnostics"]))["items"]])
        self.check_word_and_assets(result)

    @unittest.skipUnless(os.environ.get("PATENT_TEST_CHROMIUM"), "需要本地 Chromium 才执行浏览器实测")
    def test_real_drawio_and_mermaid(self):
        work = self.populate()
        result = self.cli("export", "--work", work.path)
        self.check_word_and_assets(result)
        editables = list(Path(result["assets"]).glob("*.drawio"))
        self.assertEqual(len(editables), 2, result)
        for editable in editables:
            self.assertTrue(any(node.tag == "mxCell" and node.get("edge") == "1"
                                for node in ElementTree.parse(editable).iter()))
        architecture = ElementTree.parse(Path(result["assets"]) / "diagram_01.drawio")
        labeled = next(node for node in architecture.iter("UserObject") if node.get("label") == "采集帧")
        offset = labeled.find("mxCell/mxGeometry/mxPoint[@as='offset']")
        self.assertLess(float(offset.get("y")), 0)
        with patch.object(diagrams, "drawio_renderer", side_effect=RuntimeError("test Draw.io unavailable")):
            fallback = export_disclosure(work)
        self.check_word_and_assets(fallback)
        self.assertEqual(list(Path(fallback["assets"]).glob("*.drawio")), [])
        codes = [item["code"] for item in read_json(Path(fallback["diagnostics"]))["items"]]
        self.assertIn("drawio-fallback", codes)
        self.assertNotIn("pillow-fallback", codes)

    def check_word_and_assets(self, result):
        document = Document(result["docx"])
        self.assertEqual(len([item for item in document.paragraphs if item.style.name == "Heading 1"]), 4)
        self.assertEqual(len(document.tables), 1)
        self.assertEqual(len(document.inline_shapes), 2)
        self.assertTrue(document.element.body.xpath(".//m:oMath"))
        self.assertEqual(len(list(Path(result["assets"]).glob("*.mmd"))), 2)
        for path in Path(result["assets"]).glob("*.png"):
            with Image.open(path) as image:
                image.verify()

    def test_three_word_formats_and_lossless_polish(self):
        def paragraph(document, text):
            item = document.add_paragraph(text)
            item.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
            return item

        structured = self.populate()
        with patch.object(diagrams, "drawio_runtime_path", side_effect=RuntimeError()), \
             patch.object(diagrams, "_render_with_mermaid", side_effect=RuntimeError()):
            generated = Path(export_disclosure(structured)["docx"])
        for name, headings in (
            ("旧版", ["发明内容"]),
            ("六章", ["一、技术背景与现有方案", "二、需要解决的技术问题", "三、技术方案详细说明",
                      "四、技术效果与适用边界", "五、技术关键点", "六、实施例与验证方法"]),
            ("四章", None),
        ):
            original = self.root / f"{name}.docx"
            if headings is None:
                document = Document(generated)
                paragraph(document, "采样周期是 12 ms，缺失时输出降级标志。")
            else:
                document = Document()
                document.add_paragraph("研发技术交底书" if name == "六章" else "一种验证方法")
                if name == "六章":
                    document.add_paragraph("一种验证方法")
                document.add_paragraph("摘要")
                paragraph(document, "采样周期是 12 ms，缺失时输出降级标志。")
                for heading in headings:
                    document.add_paragraph(heading)
                    paragraph(document, "判定状态用于控制输出。")
            mixed = paragraph(document, "固定")
            mixed.add_run("加粗").bold = True
            link = OxmlElement("w:hyperlink")
            link.set(qn("w:anchor"), "keep")
            mixed._p.append(link)
            document.save(original)
            before = original.read_bytes()
            extracted = extract_polish_batches(original)
            edited = copy.deepcopy(extracted)
            changed = False
            for batch in edited["batches"]:
                for item in batch["paragraphs"]:
                    if "12 ms" in item["text"]:
                        item["text"] = item["text"].replace("12 ms", "20 ms")
                    elif not changed:
                        item["text"] = item["text"].replace("。", "。 ", 1).strip() + "句意复核。"
                        changed = True
            result = apply_polish_batches(original, edited)
            self.assertGreaterEqual(result.changed, 1)
            self.assertEqual(result.rejected, 1)
            self.assertEqual(original.read_bytes(), before)
            with ZipFile(original) as input_zip, ZipFile(result.output) as output_zip:
                self.assertEqual(input_zip.namelist(), output_zip.namelist())
                for part in input_zip.namelist():
                    if part != "word/document.xml":
                        self.assertEqual(input_zip.read(part), output_zip.read(part), part)
                self.assertIn(b'w:anchor="keep"', output_zip.read("word/document.xml"))
            self.assertIn("12 ms", "\n".join(item.text for item in Document(result.output).paragraphs))
            second = apply_polish_batches(original, extracted)
            self.assertTrue(second.output.stem.endswith("_2"))
            self.assertEqual(second.output.read_bytes(), before)
            edited["sha256"] = "stale"
            with self.assertRaisesRegex(ValueError, "原稿已发生变化"):
                apply_polish_batches(original, edited)


if __name__ == "__main__":
    unittest.main()
