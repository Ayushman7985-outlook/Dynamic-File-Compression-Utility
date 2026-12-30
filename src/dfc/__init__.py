"""Dynamic File Compression Utility public API."""
from .compression import CompressionResult, compress_file
from .decompression import DecompressionResult, decompress_file
from .verification import VerificationResult, verify_file
from .detection import FileAnalysis, analyze_file
from .dictionary import train_dictionary

__all__ = [
    "CompressionResult", "DecompressionResult", "VerificationResult",
    "FileAnalysis", "analyze_file", "compress_file", "decompress_file",
    "verify_file", "train_dictionary",
]
