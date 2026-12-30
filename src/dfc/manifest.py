"""Manifest serialization and validation."""
from __future__ import annotations
import json
from pathlib import Path
from typing import Any
from .errors import ValidationError

MANIFEST_VERSION = 1

def manifest_path_for(compressed_path: str | Path) -> Path:
    return Path(f"{Path(compressed_path)}.dfc")

def write_manifest(path: str | Path, data: dict[str, Any], overwrite: bool = False) -> Path:
    target = Path(path)
    if target.exists() and not overwrite:
        raise ValidationError(f"Manifest already exists: {target}")
    payload = {"format": "dfc", "manifest_version": MANIFEST_VERSION, **data}
    target.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
    return target

def load_manifest(path: str | Path) -> dict[str, Any]:
    manifest_path = Path(path)
    try:
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValidationError(f"Cannot read manifest {manifest_path}: {exc}") from exc
    required = {"format", "manifest_version", "codec", "original_size", "compressed_size", "sha256"}
    if not isinstance(data, dict) or not required.issubset(data):
        raise ValidationError("Manifest is missing required fields")
    if data["format"] != "dfc" or data["manifest_version"] != MANIFEST_VERSION:
        raise ValidationError("Unsupported DFC manifest format or version")
    if data["codec"] not in {"gzip", "bz2", "lzma", "zstandard", "brotli"}:
        raise ValidationError("Manifest names an unsupported codec")
    return data
