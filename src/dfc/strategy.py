"""Transparent mode presets and automatic codec selection heuristics."""
from __future__ import annotations
from dataclasses import dataclass
from .detection import FileAnalysis
from .errors import CodecUnavailableError, ValidationError

MODES = ("auto", "fast", "balanced", "max", "archive", "ndjson")
CODECS = ("gzip", "bz2", "lzma", "zstandard", "brotli")
LEVELS = {"gzip": (1, 9), "bz2": (1, 9), "lzma": (0, 9), "zstandard": (1, 22), "brotli": (0, 11)}

@dataclass(frozen=True)
class CompressionPlan:
    codec: str
    level: int
    mode: str
    parallel: bool
    framed: bool
    rationale: str

def codec_available(codec: str) -> bool:
    try:
        if codec == "zstandard":
            import zstandard  # noqa: F401
        elif codec == "brotli":
            import brotli  # noqa: F401
        return True
    except ImportError:
        return False

def select_strategy(analysis: FileAnalysis, mode: str = "auto", codec: str | None = None,
                    level: int | None = None, parallel: bool = False) -> CompressionPlan:
    if mode not in MODES:
        raise ValidationError(f"mode must be one of {', '.join(MODES)}")
    if codec is not None and codec not in CODECS:
        raise ValidationError(f"codec must be one of {', '.join(CODECS)}")
    selected = codec
    why = "Codec explicitly selected" if codec else "Automatic classification heuristic"
    if selected is None:
        if mode in {"archive", "ndjson"}:
            selected = "zstandard"
            why = f"{mode} mode uses independent Zstandard frames"
        elif analysis.already_compressed:
            selected = "gzip"
            why = "High-entropy or already-compressed input: prioritize low CPU overhead"
        elif analysis.content_kind == "text" and analysis.entropy_bits_per_byte < 4.5:
            selected = "zstandard"
            why = "Low-entropy text is highly compressible; use Zstandard"
        else:
            selected = "zstandard"
            why = "Zstandard provides a balanced general-purpose default"
    if not codec_available(selected):
        raise CodecUnavailableError(f"Optional codec '{selected}' is not installed")
    defaults = {"fast": {"gzip": 1, "bz2": 1, "lzma": 0, "zstandard": 1, "brotli": 1},
                "balanced": {"gzip": 6, "bz2": 6, "lzma": 6, "zstandard": 6, "brotli": 5},
                "max": {"gzip": 9, "bz2": 9, "lzma": 9, "zstandard": 19, "brotli": 11},
                "archive": {"gzip": 6, "bz2": 6, "lzma": 6, "zstandard": 9, "brotli": 5},
                "ndjson": {"gzip": 6, "bz2": 6, "lzma": 6, "zstandard": 6, "brotli": 5}}
    actual_mode = "balanced" if mode == "auto" else mode
    chosen_level = defaults.get(actual_mode, defaults["balanced"])[selected] if level is None else level
    low, high = LEVELS[selected]
    if not low <= chosen_level <= high:
        raise ValidationError(f"{selected} level must be between {low} and {high}")
    framed = mode == "ndjson" or (selected == "zstandard" and parallel)
    return CompressionPlan(selected, chosen_level, mode, framed, framed, why)
