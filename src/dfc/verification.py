"""Manifest-based integrity verification."""
from __future__ import annotations
from dataclasses import dataclass
from pathlib import Path
from .decompression import _decompress_to_writer
from .errors import DFCError, IntegrityError
from .manifest import load_manifest, manifest_path_for

@dataclass(frozen=True)
class VerificationResult:
    valid: bool
    expected_sha256: str
    actual_sha256: str
    original_size: int
    actual_size: int
    message: str

class _HashWriter:
    def __init__(self) -> None:
        import hashlib
        self.hash = hashlib.sha256()
        self.size = 0
    def write(self, data: bytes) -> int:
        self.hash.update(data)
        self.size += len(data)
        return len(data)

def verify_file(compressed_path: str | Path, manifest_path: str | Path | None = None,
                dictionary_path: str | Path | None = None, max_output_size: int = 20 * 1024**3) -> VerificationResult:
    compressed = Path(compressed_path)
    manifest = load_manifest(manifest_path or manifest_path_for(compressed))
    if compressed.stat().st_size != manifest["compressed_size"]:
        raise IntegrityError("Compressed file size does not match manifest")
    sink = _HashWriter()
    try:
        _decompress_to_writer(compressed, sink, manifest["codec"], dictionary_path, max_output_size)
    except DFCError:
        raise
    except Exception as exc:
        raise IntegrityError(f"Compressed data is corrupt or cannot be decoded: {exc}") from exc
    actual = sink.hash.hexdigest()
    valid = actual == manifest["sha256"] and sink.size == manifest["original_size"]
    return VerificationResult(valid, manifest["sha256"], actual, manifest["original_size"], sink.size,
                              "SHA-256 and size match" if valid else "Checksum or original size mismatch")
