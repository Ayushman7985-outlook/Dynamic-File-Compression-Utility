"""Streaming compression API with optional independent parallel Zstandard frames."""
from __future__ import annotations
import bz2
import gzip
import hashlib
import lzma
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
import tempfile
import time
from .detection import analyze_file
from .dictionary import load_dictionary
from .errors import CodecUnavailableError, ValidationError
from .manifest import manifest_path_for, write_manifest
from .strategy import select_strategy

@dataclass(frozen=True)
class CompressionResult:
    input_path: str
    output_path: str
    manifest_path: str
    codec: str
    mode: str
    original_size: int
    compressed_size: int
    compression_ratio: float
    elapsed_seconds: float
    throughput_mib_s: float
    sha256: str
    chunk_info: list[dict[str, int]]
    dictionary_id: int | None

def _frame_worker(data: bytes, level: int, dict_bytes: bytes | None) -> bytes:
    import zstandard as zstd
    dictionary = zstd.ZstdCompressionDict(dict_bytes) if dict_bytes else None
    return zstd.ZstdCompressor(level=level, dict_data=dictionary, write_checksum=True).compress(data)

def _read_chunks(source, chunk_size: int, line_framed: bool):
    if not line_framed:
        while chunk := source.read(chunk_size):
            yield chunk
        return
    pending = bytearray()
    while chunk := source.read(chunk_size):
        pending.extend(chunk)
        while True:
            end = pending.find(b"\n")
            if end < 0:
                break
            if end + 1 >= chunk_size:
                yield bytes(pending[:end + 1])
                del pending[:end + 1]
                continue
            if pending.find(b"\n", end + 1) < 0 and len(pending) < chunk_size:
                break
            yield bytes(pending[:end + 1])
            del pending[:end + 1]
        while len(pending) >= chunk_size and b"\n" not in pending[:chunk_size]:
            yield bytes(pending[:chunk_size])
            del pending[:chunk_size]
    if pending:
        yield bytes(pending)

def compress_file(input_path: str | Path, output_path: str | Path | None = None, *,
                  mode: str = "auto", codec: str | None = None, level: int | None = None,
                  chunk_size: int = 1024 * 1024, parallel: bool = False,
                  workers: int | None = None, dictionary_path: str | Path | None = None,
                  overwrite: bool = False) -> CompressionResult:
    source_path = Path(input_path)
    if not source_path.is_file():
        raise ValidationError(f"Input is not a regular file: {source_path}")
    if chunk_size < 1 or chunk_size > 128 * 1024**2:
        raise ValidationError("chunk_size must be between 1 byte and 128 MiB")
    target = Path(output_path) if output_path else Path(f"{source_path}.dfcdata")
    manifest_target = manifest_path_for(target)
    if target.resolve() == source_path.resolve():
        raise ValidationError("Input and output paths must differ")
    if not overwrite and (target.exists() or manifest_target.exists()):
        raise ValidationError("Output or manifest already exists; pass overwrite=True to replace")
    target.parent.mkdir(parents=True, exist_ok=True)
    analysis = analyze_file(source_path)
    plan = select_strategy(analysis, mode, codec, level, parallel)
    if dictionary_path and plan.codec != "zstandard":
        raise ValidationError("Dictionaries are supported only with Zstandard")
    dictionary = load_dictionary(dictionary_path) if dictionary_path else None
    dict_bytes = Path(dictionary_path).read_bytes() if dictionary_path else None
    dict_id = dictionary.dict_id() if dictionary else None
    hash_obj = hashlib.sha256()
    chunk_info: list[dict[str, int]] = []
    start = time.perf_counter()
    temp_compressed = None
    temp_manifest = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.", delete=False) as output:
            temp_compressed = Path(output.name)
            with source_path.open("rb") as source:
                if plan.framed:
                    if plan.codec != "zstandard":
                        raise ValidationError("Independent frames require Zstandard")
                    workers = max(1, min(workers or (os.cpu_count() or 2), 32)) if parallel else 1
                    with ThreadPoolExecutor(max_workers=workers) as pool:
                        batch: list[bytes] = []
                        def flush_batch() -> None:
                            if not batch:
                                return
                            frames = list(pool.map(lambda data: _frame_worker(data, plan.level, dict_bytes), batch))
                            for original, frame in zip(batch, frames):
                                offset = output.tell()
                                output.write(frame)
                                chunk_info.append({"compressed_offset": offset, "compressed_size": len(frame), "original_size": len(original)})
                            batch.clear()
                        for block in _read_chunks(source, chunk_size, mode == "ndjson"):
                            hash_obj.update(block)
                            batch.append(block)
                            if len(batch) >= workers * 2:
                                flush_batch()
                        flush_batch()
                else:
                    compressor = None
                    writer = output
                    if plan.codec == "gzip":
                        writer = gzip.GzipFile(fileobj=output, mode="wb", compresslevel=plan.level)
                    elif plan.codec == "bz2":
                        compressor = bz2.BZ2Compressor(plan.level)
                    elif plan.codec == "lzma":
                        compressor = lzma.LZMACompressor(preset=plan.level)
                    elif plan.codec == "zstandard":
                        try:
                            import zstandard as zstd
                        except ImportError as exc:
                            raise CodecUnavailableError("Install zstandard") from exc
                        compressor = zstd.ZstdCompressor(level=plan.level, dict_data=dictionary,
                                                         write_checksum=True).compressobj()
                    elif plan.codec == "brotli":
                        try:
                            import brotli
                        except ImportError as exc:
                            raise CodecUnavailableError("Install brotli") from exc
                        compressor = brotli.Compressor(quality=plan.level)
                    while block := source.read(chunk_size):
                        hash_obj.update(block)
                        if plan.codec == "gzip":
                            writer.write(block)
                        elif plan.codec == "brotli":
                            output.write(compressor.process(block))
                        else:
                            output.write(compressor.compress(block))
                    if plan.codec == "gzip":
                        writer.close()
                    else:
                        output.write(compressor.finish() if plan.codec == "brotli" else compressor.flush())
            output.flush()
        compressed_size = temp_compressed.stat().st_size
        original_size = source_path.stat().st_size
        if not overwrite and (target.exists() or manifest_target.exists()):
            raise ValidationError("Output appeared during compression; refusing to overwrite")
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{manifest_target.name}.",
                                         suffix=".tmp", delete=False) as manifest_temp:
            temp_manifest = Path(manifest_temp.name)
        manifest_data = {
            "codec": plan.codec, "compression_level": plan.level, "mode": mode,
            "original_name": source_path.name, "original_size": original_size,
            "compressed_size": compressed_size, "chunk_info": chunk_info,
            "dictionary_id": dict_id, "sha256": hash_obj.hexdigest(),
            "analysis": analysis.to_dict(), "created_unix": time.time(),
        }
        write_manifest(temp_manifest, manifest_data, overwrite=True)
        if target.exists() and overwrite:
            target.unlink()
        if manifest_target.exists() and overwrite:
            manifest_target.unlink()
        temp_compressed.replace(target)
        temp_manifest.replace(manifest_target)
        elapsed = max(time.perf_counter() - start, 1e-9)
        return CompressionResult(str(source_path), str(target), str(manifest_target), plan.codec, mode,
                                 original_size, compressed_size,
                                 compressed_size / original_size if original_size else 0.0,
                                 elapsed, original_size / (1024**2) / elapsed, hash_obj.hexdigest(),
                                 chunk_info, dict_id)
    finally:
        for temp in (temp_compressed, temp_manifest):
            if temp and temp.exists():
                temp.unlink()
