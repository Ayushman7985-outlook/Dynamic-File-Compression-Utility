"""Train and inspect reusable Zstandard compression dictionaries."""
from __future__ import annotations
from pathlib import Path
from .errors import CodecUnavailableError, ValidationError

def train_dictionary(samples: list[str | Path], output_path: str | Path, dict_size: int = 112_640,
                     overwrite: bool = False) -> dict[str, int | str]:
    try:
        import zstandard as zstd
    except ImportError as exc:
        raise CodecUnavailableError("Install zstandard to train dictionaries") from exc
    target = Path(output_path)
    if target.exists() and not overwrite:
        raise ValidationError(f"Output already exists: {target}")
    if not 256 <= dict_size <= 16 * 1024 * 1024:
        raise ValidationError("dict_size must be between 256 bytes and 16 MiB")
    data_samples = []
    for sample in samples:
        path = Path(sample)
        if not path.is_file():
            raise ValidationError(f"Dictionary sample is not a file: {path}")
        data_samples.append(path.read_bytes())
    if len(data_samples) < 2:
        raise ValidationError("At least two sample files are required")
    try:
        dictionary = zstd.train_dictionary(dict_size, data_samples)
    except zstd.ZstdError as exc:
        raise ValidationError(f"Dictionary training failed: {exc}") from exc
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(dictionary.as_bytes())
    return {"path": str(target), "dictionary_id": dictionary.dict_id(), "size": target.stat().st_size}

def load_dictionary(path: str | Path | None):
    if path is None:
        return None
    try:
        import zstandard as zstd
    except ImportError as exc:
        raise CodecUnavailableError("Install zstandard to use dictionaries") from exc
    dictionary = zstd.ZstdCompressionDict(Path(path).read_bytes())
    return dictionary
