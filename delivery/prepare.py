"""Restore only the two pinned, trusted archives, into separate Docker volumes."""
import hashlib
import json
import os
import shutil
from pathlib import Path
from zipfile import ZipFile

ROOT = Path("/study")
GRAPH = Path("/graphs/4973f70eebdb43c8eb722b00d7738f20adde1af1180b5a00ec4cb0ebb9a3d516")
LOCAL = ROOT / "infrastructure/valhalla/.local"
FILES = {
    "submission-v1.0.0.zip": "f0c14fae56651e2de9d54e8fc12837ce863562d05fa3618475669492882c8a7f",
    "valhalla-hel-3.9.3.zip": "8c0c8d465fcac76692917a61d22061ea58d82328c5b0820c359c67c6c4d005e4",
}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify(root, lines):
    for line in lines.splitlines():
        expected, name = line.split("  ", 1)
        if digest(root / name) != expected:
            raise RuntimeError(f"SHA-256 mismatch: {name}")


for name, expected in FILES.items():
    print("Checking", name, flush=True)
    if digest(Path("/input") / name) != expected:
        raise SystemExit(f"Wrong archive: {name}")

if not (ROOT / ".installed").exists():
    with ZipFile("/input/submission-v1.0.0.zip") as archive:
        archive.extractall(ROOT)
    (ROOT / ".installed").touch()
verify(ROOT, (ROOT / "docs/research_files.sha256").read_text())
with ZipFile("/input/valhalla-hel-3.9.3.zip") as archive:
    if not (GRAPH / ".installed").exists():
        archive.extractall(GRAPH)
        (GRAPH / ".installed").touch()
    verify(GRAPH, archive.read("SHA256SUMS").decode())
routing = json.loads((ROOT / "data/helsinki/snapshot/manifest.json").read_bytes())["routing"]
mtime = routing["tileset_last_modified"]
os.utime(GRAPH / "tiles.tar", (mtime, mtime))
# The application mount exposes only the input manifest and the GTFS archive.
LOCAL.mkdir(parents=True, exist_ok=True)
(LOCAL / "downloads").mkdir(exist_ok=True)
for path in ("manifest.json", "downloads/hsl.zip"):
    if not (LOCAL / path).exists() or digest(LOCAL / path) != digest(GRAPH / path):
        shutil.copyfile(GRAPH / path, LOCAL / path)
(ROOT / "research_ui/.sessions").mkdir(exist_ok=True)
print("Ready. tileset_last_modified =", mtime)
