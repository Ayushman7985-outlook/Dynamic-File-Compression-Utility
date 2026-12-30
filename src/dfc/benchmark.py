"""Small real-data benchmark helper used by both CLI tests and dashboard."""
from __future__ import annotations
from pathlib import Path
import tempfile
import time
from .compression import compress_file
from .strategy import CODECS

def benchmark_file(input_path: str | Path, codecs: list[str] | None = None,
                   mode: str = "balanced", chunk_size: int = 1024 * 1024) -> list[dict[str, object]]:
    source = Path(input_path)
    results = []
    with tempfile.TemporaryDirectory(prefix="dfc-bench-") as scratch:
        for codec in codecs or list(CODECS):
            target = Path(scratch) / f"{codec}.dfcdata"
            started = time.perf_counter()
            try:
                result = compress_file(source, target, mode=mode, codec=codec, chunk_size=chunk_size)
                results.append({"codec": codec, "available": True, "compressed_size": result.compressed_size,
                                "compression_ratio": result.compression_ratio, "elapsed_seconds": result.elapsed_seconds,
                                "throughput_mib_s": result.throughput_mib_s, "error": None})
            except Exception as exc:
                results.append({"codec": codec, "available": False, "compressed_size": None,
                                "compression_ratio": None, "elapsed_seconds": time.perf_counter() - started,
                                "throughput_mib_s": None, "error": str(exc)})
    return results
