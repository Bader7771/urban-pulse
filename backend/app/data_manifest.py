"""Project dataset manifest: one record per acquired or processed dataset.

The manifest lives at backend/data/manifest.json. Records describe real files only;
`verify()` re-checks that every recorded path still exists and its hash matches.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import tempfile
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parents[1] / "data"
MANIFEST = DATA_DIR / "manifest.json"
REQUIRED = ("id", "source", "city", "crs", "units", "bounds", "processing_status", "paths", "license", "attribution")


def sha256(path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def relative(path) -> str:
    path = Path(path).resolve()
    try:
        return str(path.relative_to(DATA_DIR))
    except ValueError:
        return str(path)


def load(path: Path = MANIFEST) -> dict:
    if path.exists():
        return json.loads(path.read_text())
    return {"manifest_version": 1, "description": "UrbanPulse AI genuine dataset manifest (paths relative to backend/data)", "datasets": {}}


def record(entry: dict, path: Path = MANIFEST, hash_files: bool = True) -> dict:
    missing = [key for key in REQUIRED if entry.get(key) in (None, "", [])]
    if missing:
        raise ValueError(f"Manifest record {entry.get('id')} is missing {missing}")
    entry = dict(entry)
    files = []
    for item in entry["paths"]:
        file_path = Path(item) if Path(item).is_absolute() else DATA_DIR / item
        if not file_path.exists():
            raise ValueError(f"Manifest path does not exist: {file_path}")
        info = {"path": relative(file_path), "bytes": file_path.stat().st_size}
        if hash_files and file_path.is_file():
            info["sha256"] = sha256(file_path)
        files.append(info)
    entry["paths"] = files
    entry["recorded_at"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    manifest = load(path)
    manifest["datasets"][entry["id"]] = entry
    manifest["updated_at"] = entry["recorded_at"]
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, suffix=".json", delete=False) as stream:
        json.dump(manifest, stream, indent=2, ensure_ascii=False, allow_nan=False)
    Path(stream.name).replace(path)
    return entry


def verify(path: Path = MANIFEST) -> list[str]:
    """Return a list of problems (missing files / hash mismatches)."""
    problems = []
    for identifier, entry in load(path).get("datasets", {}).items():
        for item in entry.get("paths", []):
            file_path = DATA_DIR / item["path"]
            if not file_path.exists():
                problems.append(f"{identifier}: missing {item['path']}")
            elif item.get("sha256") and file_path.is_file() and sha256(file_path) != item["sha256"]:
                problems.append(f"{identifier}: hash mismatch {item['path']}")
    return problems
