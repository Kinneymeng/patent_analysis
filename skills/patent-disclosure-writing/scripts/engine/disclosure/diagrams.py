from __future__ import annotations

import os
import re
import uuid
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path
from ..settings import MERMAID_SCRIPT, drawio_runtime_path, verified_renderer
from .drawio import drawio_renderer
from .models import DisclosureDiagnostic, DisclosureDiagram, TechnicalDisclosure


_NODE_PATTERNS = (
    ("[", re.compile(r'(?P<id>[A-Za-z][A-Za-z0-9_]*)\s*\[\s*"?(?P<label>[^\]";]+)"?\s*\]')),
    ("{", re.compile(r'(?P<id>[A-Za-z][A-Za-z0-9_]*)\s*\{\s*"?(?P<label>[^\}";]+)"?\s*\}')),
    ("(", re.compile(r'(?P<id>[A-Za-z][A-Za-z0-9_]*)\s*\(\s*"?(?P<label>[^\)";]+)"?\s*\)')),
)


def render_disclosure_diagrams(
    disclosure: TechnicalDisclosure,
    assets_dir: Path,
    *,
    runtime_cache: Path,
    diagnostics: list[DisclosureDiagnostic] | None = None,
    allow_unrendered: bool = False,
) -> TechnicalDisclosure:
    if not disclosure.diagrams:
        return disclosure
    assets_dir.mkdir(parents=True, exist_ok=True)
    rendered: list[DisclosureDiagram] = []
    with ExitStack() as stack:
        render = None
        startup_error = ""
        try:
            runtime = drawio_runtime_path(runtime_cache)
            render = stack.enter_context(drawio_renderer(runtime))
        except Exception as exc:
            startup_error = str(exc)
        for index, diagram in enumerate(disclosure.diagrams, start=1):
            image = assets_dir / f"diagram_{index:02d}.png"
            editable = image.with_suffix(".drawio")
            image.with_suffix(".mmd").write_text(diagram.mermaid + "\n", encoding="utf-8")
            drawio_error = startup_error
            if render is not None:
                try:
                    render(diagram, image, editable)
                except Exception as exc:
                    drawio_error = str(exc)
                    editable.unlink(missing_ok=True)
                    image.unlink(missing_ok=True)
                else:
                    rendered.append(replace(diagram, image_path=image, drawio_path=editable))
                    continue

            if diagnostics is not None:
                diagnostics.append(DisclosureDiagnostic(
                    "diagram-export", "drawio-fallback",
                    f"{diagram.title} 的 Draw.io 出图失败：{drawio_error}",
                    "已切换到 Mermaid 备用出图",
                ))
            try:
                render_mermaid_flowchart(diagram.mermaid, image, diagram.title, diagnostics=diagnostics)
            except Exception as exc:
                if not allow_unrendered:
                    raise
                _record_unrendered(diagnostics, diagram.title, str(exc))
                rendered.append(diagram)
            else:
                rendered.append(replace(diagram, image_path=image, drawio_path=None))
    return replace(disclosure, diagrams=tuple(rendered))


def _record_unrendered(
    diagnostics: list[DisclosureDiagnostic] | None, title: str, error: str
) -> None:
    if diagnostics is not None:
        diagnostics.append(DisclosureDiagnostic(
            "diagram-export", "diagram-unrendered", f"{title} 无法生成图片：{error}",
            "附图目录已保留 Mermaid 图源，请复核并补图", requires_review=True,
        ))


def render_mermaid_flowchart(
    source: str,
    output: Path,
    title: str = "",
    *,
    diagnostics: list[DisclosureDiagnostic] | None = None,
) -> Path:
    normalized = _normalize_mermaid(source)
    browser_errors: list[str] = []
    try:
        runtime, _ = verified_renderer(MERMAID_SCRIPT)
    except (OSError, ValueError) as exc:
        browser_errors.append(str(exc))
        runtime = None
    if runtime is not None:
        for candidate in (source, normalized):
            if candidate != source or not browser_errors:
                try:
                    return _render_with_mermaid(candidate, output, title, runtime)
                except RuntimeError as exc:
                    browser_errors.append(str(exc))
    try:
        result = _render_with_pillow(normalized, output, title)
    except Exception as exc:
        detail = "；".join(browser_errors[-2:])
        if detail:
            raise RuntimeError(f"Mermaid 与备用图示转换均失败：{detail}；Pillow: {exc}") from exc
        raise
    if diagnostics is not None:
        _record_pillow_fallback(diagnostics, title, "；".join(browser_errors[-2:]))
    return result


def _render_with_pillow(source: str, output: Path, title: str) -> Path:
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError as exc:
        raise RuntimeError("图示生成需要 Pillow；便携包构建必须包含该依赖") from exc
    nodes, shapes, edges = _parse_flowchart(source)
    if len(nodes) < 2 or not edges:
        raise ValueError("Mermaid 图示至少需要两个相连节点")
    levels = _layout_levels(nodes, [(start, end) for start, end, _ in edges])
    max_columns = max(len(values) for values in levels.values())
    node_width, node_height = 270, 86
    horizontal_gap, vertical_gap = 70, 100
    margin_x, margin_y = 150, 90
    title_height = 60 if title else 20
    width = max(800, margin_x * 2 + max_columns * node_width + max(0, max_columns - 1) * horizontal_gap)
    height = margin_y + title_height + len(levels) * node_height + max(0, len(levels) - 1) * vertical_gap + 70
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    needs_cjk = any(not value.isascii() for value in (title, *nodes.values(), *(label for _, _, label in edges)))
    font = _font(ImageFont, 24, needs_cjk)
    title_font = _font(ImageFont, 28, needs_cjk)
    edge_font = _font(ImageFont, 19, needs_cjk)
    if title:
        draw.text((width // 2, 28), title, fill="#172033", font=title_font, anchor="ma")
    positions: dict[str, tuple[int, int, int, int]] = {}
    for level, identifiers in levels.items():
        row_width = len(identifiers) * node_width + max(0, len(identifiers) - 1) * horizontal_gap
        start_x = (width - row_width) // 2
        y = margin_y + title_height + level * (node_height + vertical_gap)
        for column, identifier in enumerate(identifiers):
            x = start_x + column * (node_width + horizontal_gap)
            positions[identifier] = (x, y, x + node_width, y + node_height)
    labels = []
    for start, end, label in edges:
        sx1, sy1, sx2, sy2 = positions[start]
        ex1, ey1, ex2, ey2 = positions[end]
        if ey1 > sy2:
            sx, ex = (sx1 + sx2) // 2, (ex1 + ex2) // 2
            middle = (sy2 + ey1) // 2
            _arrow(draw, [(sx, sy2), (sx, middle), (ex, middle), (ex, ey1)], (0, 1))
            label_at = ((sx + ex) // 2, middle - 9)
        else:
            sy, ey = (sy1 + sy2) // 2, (ey1 + ey2) // 2
            if sy == ey:
                sy -= 14
                ey += 14
            outer = min(sx1, ex1) - 45
            _arrow(draw, [(sx1, sy), (outer, sy), (outer, ey), (ex1, ey)], (1, 0))
            label_at = (outer, (sy + ey) // 2)
        if label:
            labels.append((label_at, label))
    for identifier, bounds in positions.items():
        fill = "#EDF4FF" if shapes.get(identifier) != "{" else "#FFF4D6"
        if shapes.get(identifier) == "{":
            x1, y1, x2, y2 = bounds
            draw.polygon([((x1 + x2) // 2, y1), (x2, (y1 + y2) // 2),
                          ((x1 + x2) // 2, y2), (x1, (y1 + y2) // 2)], fill=fill, outline="#315C9B", width=3)
            bounds = (x1 + 40, y1, x2 - 40, y2)
        else:
            draw.rounded_rectangle(bounds, radius=16, fill=fill, outline="#315C9B", width=3)
        _draw_wrapped(draw, bounds, nodes[identifier], font)
    for point, label in labels:
        box = draw.textbbox(point, label, font=edge_font, anchor="mm")
        draw.rectangle((box[0] - 4, box[1] - 2, box[2] + 4, box[3] + 2), fill="white")
        draw.text(point, label, fill="#172033", font=edge_font, anchor="mm")
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.tmp.png")
    try:
        image.save(temporary, format="PNG", optimize=True)
        with Image.open(temporary) as check:
            check.verify()
        temporary.replace(output)
    finally:
        if temporary.exists():
            temporary.unlink()
    return output


def _normalize_mermaid(source: str) -> str:
    lines = []
    for index, raw in enumerate((source or "").splitlines()):
        line = raw.strip()
        if not line:
            continue
        if index == 0:
            lines.append("flowchart TD")
            continue
        if line.startswith(("click ", "style ", "classDef ", "linkStyle ")):
            continue
        line = re.sub(r"<br\s*/?>", " ", line, flags=re.IGNORECASE)
        line = line.replace("；", ";")
        lines.append(line)
    if not lines:
        return "flowchart TD"
    if not lines[0].startswith("flowchart"):
        lines.insert(0, "flowchart TD")
    return "\n".join(lines)


def _render_with_mermaid(source: str, output: Path, title: str, runtime: Path) -> Path:
    try:
        from playwright.sync_api import sync_playwright
        from .cnipa_upstream.browser import launch_chromium
    except ImportError as exc:
        raise RuntimeError("Mermaid 图示生成缺少便携包内的 Playwright 或 Pillow 组件") from exc
    output.parent.mkdir(parents=True, exist_ok=True)
    temporary = output.with_name(f".{output.stem}.{uuid.uuid4().hex}.tmp.png")
    try:
        with sync_playwright() as playwright:
            browser, _label = launch_chromium(playwright, headless=True)
            context = browser.new_context(
                viewport={"width": 1600, "height": 1200},
                device_scale_factor=2,
                service_workers="block",
            )
            try:
                context.route("**/*", lambda route: route.abort())
                page = context.new_page()
                _render_mermaid_page(page, source, temporary, title, runtime)
            finally:
                context.close()
                browser.close()
        temporary.replace(output)
        return output
    except Exception as exc:
        raise RuntimeError(f"Mermaid 图示本地转换失败：{exc}") from exc
    finally:
        if temporary.exists():
            temporary.unlink()


def _render_mermaid_page(page, source: str, output: Path, title: str, runtime: Path) -> None:
    from PIL import Image

    page.set_content(
        "<html><body style='margin:0;background:white'>"
        "<main id='figure' style='display:inline-block;padding:24px;text-align:center;background:white'>"
        "<h2 id='title' style='margin:0 0 12px'></h2><div id='graph'></div></main></body></html>"
    )
    page.add_script_tag(path=str(runtime))
    page.evaluate(
        """async ({code, title, graphId}) => {
            const heading = document.getElementById('title');
            heading.textContent = title;
            heading.hidden = !title;
            mermaid.initialize({startOnLoad: false, securityLevel: 'strict', theme: 'default',
                                flowchart: {curve: 'step'}});
            const rendered = await mermaid.render(graphId, code);
            const graph = document.getElementById('graph');
            graph.innerHTML = rendered.svg;
            const svg = graph.querySelector('svg');
            svg.style.width = `${svg.viewBox.baseVal.width}px`;
            svg.style.height = 'auto';
        }""",
        {"code": source, "title": title, "graphId": f"graph-{uuid.uuid4().hex}"},
    )
    page.locator("#figure").screenshot(path=str(output), animations="disabled")
    with Image.open(output) as check:
        check.verify()


def _record_pillow_fallback(
    diagnostics: list[DisclosureDiagnostic] | None,
    title: str,
    reason: str,
) -> None:
    if diagnostics is None:
        return
    diagnostics.append(
        DisclosureDiagnostic(
            stage="diagram-export",
            code="pillow-fallback",
            message=f"{title or '图示'} 的 Mermaid 浏览器渲染未完成：{reason}",
            action="已使用本地 Pillow 备用渲染器生成有效 PNG",
        )
    )


def _parse_flowchart(source: str):
    nodes: dict[str, str] = {}
    shapes: dict[str, str] = {}
    edges: list[tuple[str, str, str]] = []
    for line in source.splitlines()[1:]:
        stripped = line.strip()
        if not stripped or stripped.startswith("%%"):
            continue
        for opening, pattern in _NODE_PATTERNS:
            def record(match, node_shape=opening):
                identifier = match.group("id")
                label = re.sub(r"<br\s*/?>", " ", match.group("label"), flags=re.IGNORECASE).strip()
                nodes[identifier] = label
                shapes[identifier] = node_shape
                return identifier

            stripped = pattern.sub(record, stripped)
        segments = stripped.rstrip(";").split("-->")
        previous = segments[0].strip()
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", previous):
            raise ValueError(f"Pillow 无法完整转换图示语句：{line.strip()}")
        for segment in segments[1:]:
            match = re.fullmatch(r'\s*(?:\|([^|]+)\|\s*)?([A-Za-z][A-Za-z0-9_]*)\s*', segment)
            if match is None:
                raise ValueError(f"Pillow 无法完整转换图示连线：{line.strip()}")
            label, target = match.groups()
            if previous == target:
                raise ValueError("Pillow 无法完整绘制指向同一节点的连线")
            edges.append((previous, target, (label or "").strip().strip('"')))
            previous = target
    # Lines such as A --> B can omit repeated node declarations.
    for start, end, _ in edges:
        nodes.setdefault(start, start)
        nodes.setdefault(end, end)
        shapes.setdefault(start, "[")
        shapes.setdefault(end, "[")
    return nodes, shapes, list(dict.fromkeys(edges))


def _layout_levels(nodes: dict[str, str], edges: list[tuple[str, str]]) -> dict[int, list[str]]:
    incoming = {name: 0 for name in nodes}
    outgoing: dict[str, list[str]] = {name: [] for name in nodes}
    for start, end in edges:
        incoming[end] = incoming.get(end, 0) + 1
        outgoing.setdefault(start, []).append(end)
    queue = [name for name in nodes if incoming.get(name, 0) == 0]
    if not queue:
        queue = [next(iter(nodes))]
    levels_for = {name: 0 for name in queue}
    visited: set[str] = set()
    while queue:
        current = queue.pop(0)
        visited.add(current)
        for target in outgoing.get(current, []):
            levels_for[target] = max(levels_for.get(target, 0), levels_for[current] + 1)
            incoming[target] -= 1
            if incoming[target] <= 0 and target not in visited:
                queue.append(target)
    for name in nodes:
        levels_for.setdefault(name, max(levels_for.values(), default=-1) + 1)
    grouped: dict[int, list[str]] = {}
    for name in nodes:
        grouped.setdefault(levels_for[name], []).append(name)
    return dict(sorted(grouped.items()))


def _arrow(draw, points, direction: tuple[int, int]) -> None:
    ex, ey = points[-1]
    dx, dy = direction
    draw.line(points, fill="#526277", width=4, joint="curve")
    draw.polygon([(ex, ey), (ex - 14 * dx + 8 * dy, ey - 14 * dy - 8 * dx),
                  (ex - 14 * dx - 8 * dy, ey - 14 * dy + 8 * dx)], fill="#526277")


def _draw_wrapped(draw, bounds, text: str, font) -> None:
    x1, y1, x2, y2 = bounds
    max_chars = max(8, (x2 - x1) // 24)
    lines = [text[index:index + max_chars] for index in range(0, len(text), max_chars)] or [text]
    if len(lines) > 3:
        raise ValueError("节点中文标签过长，Pillow 无法完整显示")
    line_height = 29
    start_y = (y1 + y2 - len(lines) * line_height) // 2
    for index, line in enumerate(lines):
        draw.text(((x1 + x2) // 2, start_y + index * line_height), line, fill="#172033", font=font, anchor="ma")


def _font(image_font, size: int, needs_cjk: bool):
    candidates = (
        os.environ.get("PATENT_DISCLOSURE_FONT", ""),
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "C:/Windows/Fonts/simsun.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/Supplemental/Songti.ttc",
    )
    for path in candidates:
        if path and Path(path).is_file():
            return image_font.truetype(path, size=size)
    if needs_cjk:
        raise ValueError("本地缺少中文字体，可通过 PATENT_DISCLOSURE_FONT 指定字体文件")
    return image_font.load_default()


__all__ = ["render_disclosure_diagrams", "render_mermaid_flowchart"]
