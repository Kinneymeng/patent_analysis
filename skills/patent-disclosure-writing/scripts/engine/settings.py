from __future__ import annotations

import base64
import hashlib
import io
import os
import tarfile
import uuid
from pathlib import Path, PurePosixPath


SKILL_ROOT = Path(__file__).resolve().parents[2]
ASSETS = SKILL_ROOT / "assets"
DRAWIO_ARCHIVE = "drawio-0.4.15.tgz"
MERMAID_SCRIPT = "mermaid.min.js"
RENDERER_HASHES = {
    DRAWIO_ARCHIVE: "t0X5MNyNe0598dlh17CQb1vpP4ENGhMmLfzdxJtK9S93dxze7gKw+SZ/tMXgZKGVE6tItavRZDj0f1CuQ6+YMQ==",
    MERMAID_SCRIPT: "5TKaYvhenABhlGIKSxAWLFJBZCSQw7HTV7aL1dJcBokM/+3PNtfgJFlv8E6Us/B1VMlQ4u8sPzjudL9TEQ06ww==",
}
DRAWIO_REQUIRED = ("index.html", "LICENSE", "img/LICENSE", "shapes/LICENSE",
                   "stencils/LICENSE", "templates/LICENSE")


def verified_renderer(name: str) -> tuple[Path, bytes]:
    path = ASSETS / "renderers" / name
    data = path.read_bytes()
    checksum = base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
    if checksum != RENDERER_HASHES[name]:
        raise ValueError(f"渲染资源校验失败，文件为 {path.name}")
    return path, data


def limited_stem(name: str) -> str:
    encoded = name.encode("utf-8")
    if len(encoded) <= 180:
        return name
    checksum = hashlib.sha256(encoded).hexdigest()[:8]
    prefix = encoded[:170].decode("utf-8", errors="ignore")
    return f"{prefix}_{checksum}"


def drawio_runtime_path(cache: Path) -> Path:
    root = (cache / "drawio-0.4.15").resolve()
    marker = root / ".integrity"
    expected = RENDERER_HASHES[DRAWIO_ARCHIVE]
    if (marker.is_file() and marker.read_text(encoding="ascii") == expected
            and all((root / name).is_file() for name in DRAWIO_REQUIRED)):
        return root
    _, data = verified_renderer(DRAWIO_ARCHIVE)
    prefix = "package/dist/drawio/"
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
        for member in archive:
            if not member.isfile() or not member.name.startswith(prefix):
                continue
            relative = PurePosixPath(member.name.removeprefix(prefix))
            destination = (root / relative).resolve()
            if ".." in relative.parts or "\\" in member.name or not destination.is_relative_to(root):
                raise ValueError(f"Draw.io 静态资源路径无效，文件为 {member.name}")
            with archive.extractfile(member) as handle:
                write_bytes(destination, handle.read())
    if not all((root / name).is_file() for name in DRAWIO_REQUIRED):
        raise FileNotFoundError("Draw.io 静态资源或随包许可不完整")
    write_bytes(marker, expected.encode("ascii"))
    return root


def write_bytes(destination: Path, data: bytes) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    temp = destination.with_name(f".{destination.name}.{uuid.uuid4().hex}.tmp")
    try:
        temp.write_bytes(data)
        os.replace(temp, destination)
    finally:
        temp.unlink(missing_ok=True)
