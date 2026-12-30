"""TAR+Zstandard folder archives and safe extraction helpers."""
from __future__ import annotations
import os
from pathlib import Path, PurePosixPath
import tarfile
import tempfile
from .compression import CompressionResult, compress_file
from .decompression import decompress_file
from .errors import ValidationError

def compress_folder(folder: str | Path, output_path: str | Path, *, level: int = 9,
                    overwrite: bool = False) -> CompressionResult:
    root = Path(folder)
    if not root.is_dir():
        raise ValidationError(f"Not a directory: {root}")
    target = Path(output_path)
    with tempfile.TemporaryDirectory(prefix="dfc-archive-") as scratch:
        tar_path = Path(scratch) / "archive.tar"
        with tarfile.open(tar_path, "w") as archive:
            for item in sorted(root.rglob("*")):
                if item.is_symlink():
                    raise ValidationError(f"Symlinks are not included in archives: {item}")
                archive.add(item, arcname=str(Path(root.name) / item.relative_to(root)), recursive=False)
        return compress_file(tar_path, target, mode="archive", codec="zstandard", level=level, overwrite=overwrite)

def _safe_member_path(root: Path, name: str) -> Path:
    pure = PurePosixPath(name.replace("\\", "/"))
    if pure.is_absolute() or any(part in {"..", ""} for part in pure.parts):
        raise ValidationError(f"Unsafe archive path: {name}")
    destination = (root / Path(*pure.parts)).resolve()
    if os.path.commonpath((str(root.resolve()), str(destination))) != str(root.resolve()):
        raise ValidationError(f"Archive member escapes extraction directory: {name}")
    return destination

def extract_archive(compressed_path: str | Path, destination: str | Path, *,
                    dictionary_path: str | Path | None = None, max_output_size: int = 20 * 1024**3,
                    overwrite: bool = False) -> list[str]:
    root = Path(destination)
    if root.exists() and any(root.iterdir()) and not overwrite:
        raise ValidationError(f"Extraction directory is not empty: {root}")
    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="dfc-extract-") as scratch:
        tar_file = Path(scratch) / "archive.tar"
        decompress_file(compressed_path, tar_file, dictionary_path=dictionary_path,
                        overwrite=True, max_output_size=max_output_size)
        extracted: list[str] = []
        total_size = 0
        with tarfile.open(tar_file, "r:") as archive:
            for member in archive.getmembers():
                target = _safe_member_path(root, member.name)
                if member.issym() or member.islnk() or not (member.isfile() or member.isdir()):
                    raise ValidationError(f"Unsupported archive entry type: {member.name}")
                if member.size < 0:
                    raise ValidationError("Archive member has negative size")
                total_size += member.size
                if total_size > max_output_size:
                    raise ValidationError("Archive extraction exceeds configured size limit")
                if member.isdir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists() and not overwrite:
                    raise ValidationError(f"Archive would overwrite existing file: {target}")
                source = archive.extractfile(member)
                if source is None:
                    raise ValidationError(f"Cannot read archive member: {member.name}")
                with source, target.open("wb") as output:
                    while chunk := source.read(1024 * 1024):
                        output.write(chunk)
                extracted.append(str(target))
        return extracted
