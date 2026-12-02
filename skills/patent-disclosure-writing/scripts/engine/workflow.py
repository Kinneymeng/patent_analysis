from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path

from .disclosure.models import PriorArtRecord, PriorArtResult, PriorArtStatus, TechnicalDisclosure
from .disclosure.scanner import scan_manifest_payload, scan_project_materials
from .disclosure.validation import (
    SECTION_TITLES,
    disclosure_section_to_payload,
    mapping_payload,
    parse_disclosure_artifacts,
    parse_disclosure_preview,
    parse_disclosure_section,
    parse_invention_candidates,
    validate_engineering_language,
)
from .settings import SKILL_ROOT, write_bytes


WORK_DIRECTORY = ".patent_disclosure_work"
WORK_VERSION = 1
CHAPTERS = tuple(SECTION_TITLES)
WRITING_STAGES = (*(f"draft-{key}" for key in CHAPTERS), "artifacts",
                  *(f"review-{key}" for key in CHAPTERS))


def read_json(path: Path) -> dict:
    return mapping_payload(path.read_text(encoding="utf-8-sig"))


def write_json(path: Path, payload: dict) -> None:
    write_bytes(path, (json.dumps(payload, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


def _digest(payload: dict) -> str:
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def start_work(
    output_dir: Path,
    idea: str,
    project_dir: Path | None,
    material_dirs: list[Path],
    prior_art: bool,
) -> Work:
    idea = idea.strip()
    if not idea and project_dir is None:
        raise ValueError("请提供技术构想或项目材料目录。")
    if idea and project_dir is not None:
        raise ValueError("项目目录作为主要来源时请单独指定。构想可搭配 --material-dir。")
    output_dir = output_dir.resolve()
    roots = list(dict.fromkeys(path.resolve() for path in ([project_dir] if project_dir else []) + material_dirs))
    evidence = [{"id": "I1", "path": "用户构想", "locator": "用户提供的构想", "excerpt": idea,
                 "kind": "idea"}] if idea else []
    manifest = {"roots": [], "documents": []}
    if roots:
        excluded = [output_dir / WORK_DIRECTORY, SKILL_ROOT]
        if not any(root.is_relative_to(output_dir) for root in roots):
            excluded.append(output_dir)
        elif output_dir.is_dir():
            excluded.extend(path for path in output_dir.iterdir()
                            if re.search(r"_技术交底书(?:_审阅稿)?(?:_\d+)?(?:_润色版(?:_\d+)?)?(?:\.docx|_assets)$", path.name))
        scan = scan_project_materials(roots, exclude_roots=excluded)
        if project_dir and not scan.readable:
            raise ValueError("指定的项目目录中没有可读的有效文字材料。")
        manifest = scan_manifest_payload(scan)
        material_number = 0
        for document in scan.readable:
            for item in document.evidence:
                material_number += 1
                evidence.append({**asdict(item), "path": str(document.path), "id": f"M{material_number}"})
    source = {"version": WORK_VERSION, "prior_art": prior_art, "evidence": evidence, "materials": manifest}
    work_path = output_dir / WORK_DIRECTORY / _digest(source)[:24]
    source_path = work_path / "source.json"
    if not source_path.is_file() or read_json(source_path) != source:
        write_json(source_path, source)
    return Work(work_path)


class Work:
    def __init__(self, path: Path):
        self.path = path.resolve()
        self.source = read_json(self.path / "source.json")
        if self.source.get("version") != WORK_VERSION or self.path.name != _digest(self.source)[:24]:
            raise ValueError("工作目录的来源或版本不匹配，请重新执行 start。")
        self.stages = ("candidates", "plan", *(("prior-art",) if self.source["prior_art"] else ()), *WRITING_STAGES)

    @property
    def output_dir(self) -> Path:
        return self.path.parent.parent

    def cached(self, before: str | None = None) -> tuple[dict, str]:
        previous = _digest(self.source)
        stages = {}
        for name in self.stages:
            if name == before:
                break
            try:
                entry = read_json(self.path / f"{name}.json")
            except (OSError, ValueError):
                break
            if entry.get("previous") != previous or not isinstance(entry.get("data"), dict):
                break
            stages[name] = entry
            previous = _digest(entry)
        return stages, previous

    def status(self) -> dict:
        stages, _ = self.cached()
        return {"work": str(self.path), "source": str(self.path / "source.json"),
                "completed": list(stages), "next": next((name for name in self.stages if name not in stages), "export")}

    def save(self, stage: str, payload: dict, review_draft: bool = False) -> dict:
        if stage not in self.stages or stage == "prior-art":
            raise ValueError(f"不可通过 save 写入阶段 {stage}。")
        if review_draft and stage != "artifacts":
            raise ValueError("save --review-draft 只用于归档可用但缺图的图文阶段。")
        data, previous = self._dependencies(stage)
        normalized = _validate(stage, payload, data, review_draft)
        return self._store(stage, normalized, previous, review_draft)

    def search(self, terms: list[str]) -> dict:
        from .disclosure.prior_art import CnipaPriorArtSearcher, PriorArtSearchError, normalize_search_terms

        _, previous = self._dependencies("prior-art")
        keywords = normalize_search_terms(terms)
        if not keywords:
            raise ValueError("查新至少需要提供一个具体技术检索词。")
        current, _ = self.cached()
        prior = current.get("prior-art")
        if prior and tuple(prior["data"]["keywords"]) == keywords:
            return {**self.status(), "prior_art": prior["data"]}
        try:
            result = CnipaPriorArtSearcher().search(keywords)
        except PriorArtSearchError as exc:
            result = exc.partial or PriorArtResult(PriorArtStatus.FAILED, keywords=keywords, message=str(exc))
        return {**self._store("prior-art", asdict(result), previous), "prior_art": asdict(result)}

    def _dependencies(self, stage: str) -> tuple[dict, str]:
        if stage not in self.stages:
            raise ValueError(f"本次工作未启用 {stage} 阶段。")
        entries, previous = self.cached(before=stage)
        if len(entries) != self.stages.index(stage):
            raise ValueError(f"请先完成 {self.status()['next']} 阶段。")
        return {key: value["data"] for key, value in entries.items()}, previous

    def _store(self, stage: str, payload: dict, previous: str, review_draft: bool = False) -> dict:
        write_json(self.path / f"{stage}.json", {"previous": previous, "review_draft": review_draft, "data": payload})
        return self.status()


def _validate(stage: str, payload: dict, data: dict, review_draft: bool) -> dict:
    if stage == "candidates":
        candidates = parse_invention_candidates(payload)
        for raw, candidate in zip(payload["候选方案"], candidates):
            raw["推荐"] = candidate.recommended
            raw["编号"] = candidate.candidate_id
        if len({item.candidate_id for item in candidates}) != len(candidates):
            raise ValueError("候选方案编号不得重复。")
        return payload
    if stage == "plan":
        parse_disclosure_preview(payload, selected_title(data), "project", PriorArtResult.disabled())
        return payload
    if stage == "artifacts":
        parse_disclosure_artifacts(payload, allow_missing_diagrams=review_draft)
        return payload
    number = stage.split("-", 1)[1]
    section = parse_disclosure_section(payload, number)
    validate_engineering_language(TechnicalDisclosure(selected_title(data), "", sections=(section,)))
    return disclosure_section_to_payload(section)


def selected_title(data: dict) -> str:
    return next(item["标题"].strip() for item in data["candidates"]["候选方案"] if item["推荐"])


def prior_art_from(data: dict) -> PriorArtResult:
    result = data.get("prior-art")
    if result is None:
        return PriorArtResult.disabled()
    return PriorArtResult(
        status=PriorArtStatus(result["status"]),
        searched_at=result["searched_at"], keywords=tuple(result["keywords"]),
        ipc_codes=tuple(result["ipc_codes"]),
        records=tuple(PriorArtRecord(**item) for item in result["records"]),
        message=result["message"],
    )
