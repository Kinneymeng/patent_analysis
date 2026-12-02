from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path

sys.dont_write_bytecode = True

from engine.settings import ASSETS
from engine.workflow import WRITING_STAGES, Work, read_json, start_work, write_json


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description="技术交底书与润色的本地文件工具")
    commands = cli.add_subparsers(dest="command", required=True)

    start = commands.add_parser("start", help="读取来源并定位可续跑的工作目录")
    source = start.add_mutually_exclusive_group(required=True)
    source.add_argument("--idea")
    source.add_argument("--idea-file", type=Path)
    source.add_argument("--project-dir", type=Path)
    start.add_argument("--material-dir", type=Path, action="append", default=[])
    start.add_argument("--output-dir", type=Path, default=Path("技术交底书"))
    start.add_argument("--prior-art", action="store_true", help="为明确要求的公开查新启用独立阶段")

    status = commands.add_parser("status", help="查看已校验的阶段与下一步")
    status.add_argument("--work", required=True, type=Path)

    save = commands.add_parser("save", help="校验并保存 Agent 撰写的阶段 JSON")
    save.add_argument("--work", required=True, type=Path)
    save.add_argument("--stage", required=True, choices=("candidates", "plan", *WRITING_STAGES))
    save.add_argument("--input", required=True, type=Path)
    save.add_argument("--review-draft", action="store_true", help="图文阶段缺图，经修订后仍需复核")

    search = commands.add_parser("prior-art", help="根据明确提供的公开检索词执行国知局检索")
    search.add_argument("--work", required=True, type=Path)
    search.add_argument("--term", action="append", required=True)

    export = commands.add_parser("export", help="校验四章审校稿并生成 Word 与附图")
    export.add_argument("--work", required=True, type=Path)
    export.add_argument("--review-draft", action="store_true", help="可用正文中仍有方案一致性或符号说明待复核")
    export.add_argument("--issue", action="append", default=[], help="审校后仍待核实的具体问题")

    extract = commands.add_parser("polish-extract", help="提取交底书 DOCX 的可编辑段落")
    extract.add_argument("--input", required=True, type=Path)
    extract.add_argument("--output", required=True, type=Path)

    apply = commands.add_parser("polish-apply", help="校验润色结果并另存 DOCX")
    apply.add_argument("--input", required=True, type=Path)
    apply.add_argument("--edits", required=True, type=Path)
    apply.add_argument("--output-dir", type=Path)
    return cli


def run(args: argparse.Namespace) -> dict:
    if args.command == "start":
        idea = args.idea_file.read_text(encoding="utf-8-sig") if args.idea_file else args.idea or ""
        work = start_work(args.output_dir, idea, args.project_dir, args.material_dir, args.prior_art)
        return {**work.status(), "templates": str(ASSETS / "stages.json")}
    if args.command == "status":
        return Work(args.work).status()
    if args.command == "save":
        return Work(args.work).save(args.stage, read_json(args.input), args.review_draft)
    if args.command == "prior-art":
        return Work(args.work).search(args.term)
    if args.command == "export":
        from engine.export import export_disclosure

        return export_disclosure(Work(args.work), args.review_draft, tuple(args.issue))
    if args.command == "polish-extract":
        from engine.disclosure_polish import extract_polish_batches

        if args.input.resolve() == args.output.resolve() or args.output.suffix.lower() != ".json":
            raise ValueError("请为提取结果指定独立的 .json 文件。")
        result = extract_polish_batches(args.input)
        write_json(args.output, result)
        return {"extracted": str(args.output.resolve()), "batches": len(result["batches"]),
                "paragraphs": sum(len(item["paragraphs"]) for item in result["batches"])}
    from engine.disclosure_polish import apply_polish_batches

    result = apply_polish_batches(args.input, read_json(args.edits), args.output_dir)
    return {**asdict(result), "output": str(result.output.resolve())}


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")
    args = parser().parse_args()
    try:
        result = run(args)
    except (ValueError, OSError, RuntimeError, ImportError) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
