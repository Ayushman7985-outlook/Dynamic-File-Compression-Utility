from __future__ import annotations
import json
import os
from pathlib import Path
import pytest
from dfc import compress_file, decompress_file, verify_file
from dfc.archive import compress_folder, extract_archive
from dfc.dictionary import train_dictionary
from dfc.errors import IntegrityError, ValidationError
from dfc.strategy import CODECS, codec_available

AVAILABLE = [codec for codec in CODECS if codec_available(codec)]

@pytest.mark.parametrize("codec", AVAILABLE)
@pytest.mark.parametrize(
    "payload",
    [b"", b"alpha beta gamma\n" * 400, bytes(range(256)) * 256],
    ids=["empty", "text", "binary"],
)
def test_codec_round_trip_and_manifest(tmp_path: Path, codec: str, payload: bytes) -> None:
    original = tmp_path / "input.bin"
    original.write_bytes(payload)
    packed = tmp_path / f"packed-{codec}"
    result = compress_file(original, packed, codec=codec, mode="balanced")
    assert result.original_size == len(payload)
    assert Path(result.manifest_path).exists()
    restored = tmp_path / f"restored-{codec}"
    decompressed = decompress_file(packed, restored)
    assert decompressed.bytes_written == len(payload)
    assert restored.read_bytes() == payload
    assert verify_file(packed).valid

@pytest.mark.parametrize("mode", ["auto", "fast", "balanced", "max", "archive"])
def test_compression_modes(tmp_path: Path, mode: str) -> None:
    original = tmp_path / "story.txt"
    original.write_text("mode selection exercise " * 500, encoding="utf-8")
    packed = tmp_path / f"{mode}.dfcdata"
    result = compress_file(original, packed, mode=mode)
    assert result.codec in CODECS
    assert verify_file(packed).valid

@pytest.mark.parametrize("codec", AVAILABLE)
def test_empty_and_corrupted_stream_behavior(tmp_path: Path, codec: str) -> None:
    original = tmp_path / "empty.dat"
    original.write_bytes(b"")
    packed = tmp_path / f"{codec}.packed"
    compress_file(original, packed, codec=codec)
    raw = bytearray(packed.read_bytes())
    assert raw
    raw[-1] ^= 0xFF
    packed.write_bytes(raw)
    with pytest.raises((IntegrityError, ValidationError, OSError, EOFError, ValueError)):
        verify_file(packed)

def test_parallel_zstandard_frames(tmp_path: Path) -> None:
    original = tmp_path / "large.txt"
    original.write_bytes((b"parallel-frame-test\n" * 90_000))
    packed = tmp_path / "parallel.zstdata"
    result = compress_file(original, packed, codec="zstandard", parallel=True,
                           workers=3, chunk_size=256 * 1024, mode="balanced")
    assert len(result.chunk_info) > 1
    restored = tmp_path / "restored.txt"
    decompress_file(packed, restored)
    assert restored.read_bytes() == original.read_bytes()
    assert verify_file(packed).valid

def test_ndjson_frame_boundaries_and_round_trip(tmp_path: Path) -> None:
    original = tmp_path / "events.ndjson"
    original.write_text("".join(json.dumps({"id": i, "event": "click"}) + "\n" for i in range(1000)), encoding="utf-8")
    packed = tmp_path / "events.frames"
    result = compress_file(original, packed, mode="ndjson", chunk_size=1024)
    assert result.codec == "zstandard"
    assert len(result.chunk_info) > 1
    restored = tmp_path / "events-restored.ndjson"
    decompress_file(packed, restored)
    assert restored.read_bytes() == original.read_bytes()

def test_overwrite_protection_and_output_limit(tmp_path: Path) -> None:
    original = tmp_path / "data.txt"
    original.write_text("hello" * 1000)
    packed = tmp_path / "data.comp"
    compress_file(original, packed)
    with pytest.raises(ValidationError):
        compress_file(original, packed)
    with pytest.raises(ValidationError):
        decompress_file(packed, tmp_path / "limited", max_output_size=10)

def test_dictionary_train_reuse_and_validation(tmp_path: Path) -> None:
    samples = []
    for index in range(12):
        sample = tmp_path / f"sample-{index}.txt"
        sample.write_text((f"customer-{index} product service status\n" * 200), encoding="utf-8")
        samples.append(sample)
    dictionary = tmp_path / "common.dict"
    trained = train_dictionary(samples, dictionary, dict_size=512)
    assert trained["dictionary_id"] > 0
    source = tmp_path / "dictionary-input.txt"
    source.write_text("customer-7 product service status\n" * 100, encoding="utf-8")
    packed = tmp_path / "dict.zst"
    compress_file(source, packed, codec="zstandard", dictionary_path=dictionary)
    restored = tmp_path / "dict-restored.txt"
    decompress_file(packed, restored, dictionary_path=dictionary)
    assert restored.read_bytes() == source.read_bytes()
    assert verify_file(packed, dictionary_path=dictionary).valid

def test_folder_archive_and_safe_extract(tmp_path: Path) -> None:
    folder = tmp_path / "source"
    folder.mkdir()
    (folder / "note.txt").write_text("archive me" * 100)
    nested = folder / "nested"
    nested.mkdir()
    (nested / "data.bin").write_bytes(os.urandom(2048))
    packed = tmp_path / "folder.tar.zst"
    compress_folder(folder, packed)
    out = tmp_path / "extracted"
    extracted = extract_archive(packed, out)
    assert len(extracted) == 2
    assert (out / "source" / "note.txt").read_text() == (folder / "note.txt").read_text()

def test_manifest_detects_compressed_file_tampering(tmp_path: Path) -> None:
    source = tmp_path / "input.txt"
    source.write_text("integrity" * 100)
    packed = tmp_path / "output.dfcdata"
    compress_file(source, packed)
    packed.write_bytes(packed.read_bytes() + b"corrupt")
    with pytest.raises(IntegrityError):
        verify_file(packed)
