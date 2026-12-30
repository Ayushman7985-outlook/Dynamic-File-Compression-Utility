"""Domain-specific exceptions used by the DFC API and CLI."""

class DFCError(Exception):
    """Base class for expected DFC failures."""

class ValidationError(DFCError, ValueError):
    """Raised for invalid paths, settings, or manifest data."""

class IntegrityError(DFCError):
    """Raised when decompressed data does not match its manifest."""

class CodecUnavailableError(DFCError):
    """Raised when an optional codec is requested but not installed."""
