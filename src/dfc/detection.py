"""File classification from extension, signatures, MIME hints, and samples."""
from __future__ import annotations
from collections import Counter
from dataclasses import asdict, dataclass
import math
import mimetypes
from pathlib import Path

@dataclass(frozen=True)
class FileAnalysis:
    path: str
    extension: str
    mime_type: str | None
    detected_type: str
    content_kind: str
    entropy_bits_per_byte: float
    sample_size: int
    is_ndjson: bool
    already_compressed: bool

    def to_dict(self) -> dict[str, object]:
        return asdict(self)

_COMPRESSED_EXTS = {".zip", ".gz", ".bz2", ".xz", ".7z", ".rar", ".zst", ".br", ".jpg", ".jpeg", ".png", ".mp3", ".mp4", ".pdf", ".webp"}
_SIGNATURES = [(b"\x1f\x8b", "gzip"), (b"BZh", "bzip2"), (b"\xfd7zXZ\x00", "xz"), (b"(\xb5/\xfd", "zstandard"), (b"PK\x03\x04", "zip"), (b"\x89PNG\r\n\x1a\n", "png"), (b"\xff\xd8\xff", "jpeg"), (b"%PDF-", "pdf"), (b"GIF87a", "gif"), (b"GIF89a", "gif")]

def _entropy(data: bytes) -> float:
    if not data:
        return 0.0
    counts = Counter(data)
    size = len(data)
    return -sum((n / size) * math.log2(n / size) for n in counts.values())

def analyze_file(path: str | Path, sample_bytes: int = 256 * 1024) -> FileAnalysis:
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"Not a regular file: {file_path}")
    if sample_bytes < 1:
        raise ValueError("sample_bytes must be positive")
    with file_path.open("rb") as source:
        sample = source.read(sample_bytes)
    ext = file_path.suffix.lower()
    mime, _ = mimetypes.guess_type(file_path.name)
    signature = next((name for magic, name in _SIGNATURES if sample.startswith(magic)), None)
    detected = signature or (mime or "application/octet-stream")
    try:
        sample.decode("utf-8")
        text_like = b"\x00" not in sample
    except UnicodeDecodeError:
        text_like = False
    lines = [line.strip() for line in sample.splitlines() if line.strip()]
    json_lines = bool(lines)
    if json_lines:
        import json
        for line in lines[:100]:
            try:
                json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                json_lines = False
                break
    entropy = _entropy(sample)
    return FileAnalysis(
        path=str(file_path), extension=ext, mime_type=mime, detected_type=detected,
        content_kind="text" if text_like else "binary", entropy_bits_per_byte=round(entropy, 4),
        sample_size=len(sample), is_ndjson=json_lines,
        already_compressed=ext in _COMPRESSED_EXTS or signature in {"gzip", "bzip2", "xz", "zstandard", "zip"} or entropy >= 7.85,
    )
