from __future__ import annotations

import itertools
import os
import uuid
from dataclasses import asdict, replace
from pathlib import Path

from .disclosure import diagrams
from .disclosure.math_to_omml import latex_to_omml_with_fallback
from .disclosure.models import DisclosureDiagnostic, PriorArtStatus, TechnicalDisclosure
from .disclosure.validation import (
    effect_claim_problem,
    parse_disclosure_preview,
    parse_technical_disclosure,
    split_claims,
    undefined_formula_symbols,
    unsupported_prior_art_claim,
    validate_disclosure_against_preview,
    validate_effect_claims,
)
from .disclosure_docx import build_technical_disclosure_document, validate_technical_disclosure_docx
from .settings import limited_stem
from .workflow import CHAPTERS, Work, prior_art_from, selected_title, write_json


def export_disclosure(work: Work, review_draft: bool = False, issues: tuple[str, ...] = ()) -> dict:
    entries, _ = work.cached()
    if len(entries) != len(work.stages):
        raise ValueError(f"请先完成 {work.status()['next']} 阶段。")
    data = {stage: entry["data"] for stage, entry in entries.items()}
    prior_art = prior_art_from(data)
    title = selected_title(data)
    preview = parse_disclosure_preview(data["plan"], title, "project", prior_art)
    pending_artifacts = entries["artifacts"]["review_draft"]
    manuscript = parse_technical_disclosure({
        "标题": title,
        **data["artifacts"],
        "章节": [data[f"review-{number}"]["章节"] for number in CHAPTERS],
    }, title, allow_missing_diagrams=pending_artifacts)
    source = "\n".join(item["excerpt"] for item in work.source["evidence"])
    validate_effect_claims(manuscript, source)
    for clause in split_claims(manuscript.abstract):
        if problem := effect_claim_problem(clause, source):
            raise ValueError(problem)
    if prior_art.status in {PriorArtStatus.DISABLED, PriorArtStatus.FAILED, PriorArtStatus.EMPTY}:
        for clause in split_claims("\n".join([manuscript.abstract, *manuscript.all_paragraphs()])):
            if unsupported_prior_art_claim(clause, prior_art.status):
                raise ValueError("请按实际检索状态改写背景及摘要中的查新陈述。")
    diagnostics = [
        _issue("technical-review", "open-question", question)
        for question in dict.fromkeys((*preview.open_questions, *issues))
        if question.strip()
    ]
    if prior_art.status in {PriorArtStatus.PARTIAL, PriorArtStatus.FAILED}:
        diagnostics.append(_issue("prior-art", prior_art.status.value, prior_art.message))
    if pending_artifacts:
        present = {item.kind for item in manuscript.diagrams}
        for kind in sorted({"系统架构图", "流程图"} - present):
            diagnostics.append(_issue("artifacts", "missing-diagram", f"需补充{kind}。"))
    try:
        validate_disclosure_against_preview(manuscript, preview, allow_missing_diagrams=pending_artifacts)
    except ValueError as exc:
        if not review_draft:
            raise
        diagnostics.append(_issue("technical-review", "plan-consistency", str(exc)))
    for formula, undefined in undefined_formula_symbols(manuscript):
        detail = f"{formula.label} 的符号说明待补充：{'、'.join(undefined)}"
        if not review_draft:
            raise ValueError(detail)
        diagnostics.append(_issue("formula", "undefined-symbol", detail))
    for formula in manuscript.formulas:
        conversion = latex_to_omml_with_fallback(formula.latex)
        if conversion.mode != "structured":
            diagnostics.append(DisclosureDiagnostic(
                "formula-export", f"formula-{conversion.mode}",
                f"{formula.label} 的结构化 Word 公式转换未完成：{conversion.error}",
                "已使用 Word 可编辑线性公式" if conversion.mode == "linear" else "已保留 LaTeX，请复核公式",
                requires_review=conversion.mode == "raw",
            ))
    return _render_and_publish(work, manuscript, diagnostics)


def _issue(stage: str, code: str, message: str) -> DisclosureDiagnostic:
    return DisclosureDiagnostic(stage, code, message, "请结合原始材料复核", requires_review=True)


def _render_and_publish(work: Work, manuscript: TechnicalDisclosure, diagnostics: list[DisclosureDiagnostic]) -> dict:
    stage = work.path / f"publish-{uuid.uuid4().hex}"
    stage.mkdir()
    staged_docx = stage / "disclosure.docx"
    staged_assets = stage / "assets"
    staged_assets.mkdir()
    try:
        rendered = diagrams.render_disclosure_diagrams(
            manuscript, staged_assets, runtime_cache=work.path.parent / "renderers",
            diagnostics=diagnostics, allow_unrendered=True,
        )
        rendered = replace(rendered, diagnostics=tuple(diagnostics))
        build_technical_disclosure_document(rendered).save(staged_docx)
        validate_technical_disclosure_docx(staged_docx, rendered)
        if diagnostics:
            write_json(staged_assets / "diagnostics.json", {"items": [asdict(item) for item in diagnostics]})
        stem = limited_stem(manuscript.title) + "_技术交底书" + ("_审阅稿" if rendered.review_items else "")
        word, assets = _publish(work.output_dir, stem, staged_docx, staged_assets)
        return {
            "docx": str(word), "assets": str(assets), "review_draft": bool(rendered.review_items),
            "diagnostics": str(assets / "diagnostics.json") if diagnostics else None,
        }
    finally:
        staged_docx.unlink(missing_ok=True)
        for path in staged_assets.iterdir():
            path.unlink()
        staged_assets.rmdir()
        stage.rmdir()


def _publish(output_dir: Path, stem: str, staged_docx: Path, staged_assets: Path) -> tuple[Path, Path]:
    for serial in itertools.count(1):
        name = stem if serial == 1 else f"{stem}_{serial}"
        word, assets = output_dir / f"{name}.docx", output_dir / f"{name}_assets"
        if word.exists():
            continue
        try:
            assets.mkdir()
        except FileExistsError:
            continue
        copies = []
        published = False
        try:
            for path in sorted(staged_assets.iterdir()):
                target = assets / path.name
                copies.append(target)
                with target.open("xb") as handle:
                    handle.write(path.read_bytes())
            if os.name == "nt":
                staged_docx.rename(word)
            else:
                os.link(staged_docx, word)
            published = True
            return word, assets
        except FileExistsError:
            if not word.exists():
                raise
        finally:
            if not published:
                for path in copies:
                    path.unlink(missing_ok=True)
                assets.rmdir()
