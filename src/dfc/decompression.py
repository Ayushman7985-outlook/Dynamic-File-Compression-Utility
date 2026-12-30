"""Streaming decompression for all supported lossless codecs."""
from __future__ import annotations
import bz2
import gzip
import lzma
from dataclasses import dataclass
from pathlib import Path
from .dictionary import load_dictionary
from .errors import CodecUnavailableError, IntegrityError, ValidationError
from .manifest import load_manifest, manifest_path_for
from .strategy import CODECS

@dataclass(frozen=True)
class DecompressionResult:
    output_path: str
    original_size: int
    bytes_written: int
    codec: str

def _decompress_to_writer(source_path: str | Path, destination, codec: str,
                          dictionary_path: str | Path | None = None,
                          max_output_size: int = 20 * 1024**3) -> int:
    if codec not in CODECS:
        raise ValidationError(f"Unsupported codec: {codec}")
    written = 0
    def emit(data: bytes) -> None:
        nonlocal written
        if not data:
            return
        if written + len(data) > max_output_size:
            raise ValidationError(f"Decompressed output exceeds limit ({max_output_size} bytes)")
        destination.write(data)
        written += len(data)
    path = Path(source_path)
    with path.open("rb") as compressed:
        if codec in {"gzip", "bz2", "lzma"}:
            if codec == "gzip":
                reader_context = gzip.GzipFile(fileobj=compressed, mode="rb")
            else:
                opener = {"bz2": bz2.BZ2File, "lzma": lzma.LZMAFile}[codec]
                reader_context = opener(compressed, "rb")
            with reader_context as reader:
                while chunk := reader.read(1024 * 1024):
                    emit(chunk)
        elif codec == "brotli":
            try:
                import brotli
            except ImportError as exc:
                raise CodecUnavailableError("Install brotli to decompress this file") from exc
            decoder = brotli.Decompressor()
            while chunk := compressed.read(1024 * 1024):
                emit(decoder.process(chunk))
            if not decoder.is_finished():
                raise IntegrityError("Incomplete Brotli stream")
        else:
            try:
                import zstandard as zstd
            except ImportError as exc:
                raise CodecUnavailableError("Install zstandard to decompress this file") from exc
            dictionary = load_dictionary(dictionary_path)
            dctx = zstd.ZstdDecompressor(dict_data=dictionary)
            with dctx.stream_reader(compressed, read_across_frames=True) as reader:
                while chunk := reader.read(1024 * 1024):
                    emit(chunk)
    return written

def decompress_file(compressed_path: str | Path, output_path: str | Path | None = None,
                    manifest_path: str | Path | None = None, dictionary_path: str | Path | None = None,
                    overwrite: bool = False, max_output_size: int = 20 * 1024**3) -> DecompressionResult:
    compressed = Path(compressed_path)
    manifest = load_manifest(manifest_path or manifest_path_for(compressed))
    target = Path(output_path) if output_path else Path(manifest.get("original_name", compressed.stem))
    if target.exists() and not overwrite:
        raise ValidationError(f"Output already exists: {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    import tempfile
    temp_name = None
    try:
        with tempfile.NamedTemporaryFile(dir=target.parent, prefix=f".{target.name}.", delete=False) as temp:
            temp_name = temp.name
            size = _decompress_to_writer(compressed, temp, manifest["codec"], dictionary_path, max_output_size)
            temp.flush()
        if size != manifest["original_size"]:
            raise IntegrityError("Decompressed size does not match manifest")
        if target.exists() and not overwrite:
            raise ValidationError(f"Output already exists: {target}")
        Path(temp_name).replace(target)
        return DecompressionResult(str(target), size, size, manifest["codec"])
    finally:
        if temp_name and Path(temp_name).exists():
            Path(temp_name).unlink()
