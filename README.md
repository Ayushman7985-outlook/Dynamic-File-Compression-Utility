# Dynamic File Compression Utility (DFC)

A student-friendly, intermediate Python project that inspects a file, chooses or accepts a lossless codec, compresses it in bounded memory, writes a JSON `.dfc` sidecar manifest, and verifies the restored bytes with SHA-256. It includes a Python API, PowerShell-friendly CLI, Streamlit dashboard, real codec benchmarks, tests, Zstandard dictionaries, and TAR+Zstandard folder support.

> The original file is never deleted. Compressed data and metadata are separate: an output such as `report.txt.dfcdata` is accompanied by `report.txt.dfcdata.dfc`.

## Requirements and installation (Windows PowerShell)

Python 3.10 or newer is required. Open PowerShell in this folder:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e ".[test]"
```

If script activation is restricted, invoke the environment's interpreter directly: `\.venv\Scripts\python.exe -m pip install -e ".[test]"`. The pure standard-library codecs (gzip, bz2, lzma) are always present; Zstandard, Brotli, Streamlit, and Plotly are declared dependencies.

## Quick start

```powershell
python -m dfc.cli compress .\samples\sample.txt --mode auto -o .\sample.dfcdata
python -m dfc.cli verify .\sample.dfcdata
python -m dfc.cli decompress .\sample.dfcdata -o .\sample-restored.txt
python -m pytest
streamlit run .\app.py
```

After editable installation, `dfc` is also available as a command. The dashboard allows uploading files, selecting a mode and codec, compressing/decompressing/verifying, downloading output and manifest, and running actual per-codec benchmarks on the uploaded content.

## CLI reference

```powershell
# Automatic analysis and strategy selection
python -m dfc.cli compress .\input.txt -o .\input.dfcdata --mode auto
# Choose codec/level; use independent Zstandard frames for parallel compression
python -m dfc.cli compress .\input.txt -o .\input.zst --codec zstandard --level 8 --parallel --workers 4
# Decompression and verification (dictionary path is required for dictionary streams)
python -m dfc.cli decompress .\input.zst -o .\restored.txt
python -m dfc.cli verify .\input.zst
# Train a reusable dictionary from at least two representative sample files
python -m dfc.cli train-dict .\samples\a.txt .\samples\b.txt .\samples\c.txt -o .\common.dict --size 8192
python -m dfc.cli compress .\input.jsonl -o .\input.zst --codec zstandard --dictionary .\common.dict
python -m dfc.cli decompress .\input.zst -o .\restored.jsonl --dictionary .\common.dict
```

Outputs are refused if they already exist; use `--overwrite` deliberately. Decompression defaults to a 20 GiB output ceiling, adjustable with `--max-output-size`.

## Python API

```python
from dfc import analyze_file, compress_file, decompress_file, verify_file

analysis = analyze_file("events.jsonl")
print(analysis.content_kind, analysis.entropy_bits_per_byte, analysis.is_ndjson)

result = compress_file(
    "events.jsonl", "events.dfcdata",
    mode="ndjson", chunk_size=256 * 1024, parallel=False,
)
print(result.codec, result.compression_ratio, result.throughput_mib_s)
print(verify_file(result.output_path).valid)
decompress_file(result.output_path, "events-restored.jsonl")
```

`compress_file` returns sizes, selected codec/mode, elapsed time, throughput, SHA-256, independent frame boundaries, and dictionary ID where applicable. Every stream gets a matching JSON manifest containing original/compressed sizes, codec, level, mode, source name, chunk metadata, optional dictionary ID, detection summary, and checksum.

## Modes and codecs

| Mode       | Behavior                                                                                                                                                                          |
| ---------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `auto`     | Inspects extension/signature/MIME, sample text/binary properties, and byte entropy; selects a codec and balanced level. Heuristics are transparent, not a machine-learning claim. |
| `fast`     | Low-compute level preset for the selected/automatic codec.                                                                                                                        |
| `balanced` | General-purpose level preset.                                                                                                                                                     |
| `max`      | Higher-compression preset, typically slower and potentially more memory-intensive.                                                                                                |
| `archive`  | Archive-oriented preset; folder helper creates TAR then compresses it with Zstandard.                                                                                             |
| `ndjson`   | Writes independent Zstandard frames on line boundaries where possible; one very long line may be split at the configured chunk boundary.                                          |

Codecs: gzip, bzip2, LZMA/XZ, Zstandard, and Brotli. `parallel=True` uses independent Zstandard frames and ordered thread-pool compression; concatenated Zstandard frames decode as a single byte stream. Optional codec imports are checked when requested. Compression ratios depend on input; already-compressed and high-entropy files may grow slightly.

## Folder archives

```python
from dfc.archive import compress_folder, extract_archive

compress_folder("project-data", "project-data.tar.zst")
paths = extract_archive("project-data.tar.zst", "restored-project")
```

Archive creation rejects symlinks. Extraction validates member paths, rejects links/special files, applies an aggregate size limit, and will not overwrite existing files unless explicitly allowed. This project does not restore owner, ACL, or special filesystem metadata.

## Architecture

```mermaid
flowchart LR
    Input[File or folder] --> Detect[Detection and sampling]
    Detect --> Plan[Strategy and mode]
    Plan --> Codec[Streaming codec workers]
    Codec --> Data[Compressed stream]
    Codec --> Meta[.dfc JSON manifest + SHA-256]
    Data --> Decode[Streaming decompressor]
    Meta --> Decode
    Decode --> Verify[Size and checksum verification]
    Verify --> Output[Restored bytes]
    API[Reusable Python API] --> Detect
    API --> Codec
    CLI[argparse CLI] --> API
    UI[Streamlit + Plotly dashboard] --> API
```

### Project layout

- `src/dfc/detection.py`, `strategy.py`: bounded file sampling, entropy/content classification, and explicit mode presets.
- `compression.py`, `decompression.py`, `verification.py`, `manifest.py`: streaming codecs, metadata, output limits, checksum verification.
- `dictionary.py`, `archive.py`: optional Zstandard dictionary workflow and safe folder archive helpers.
- `cli.py`, `benchmark.py`: argparse interface and real-data measurement API.
- `app.py`: Streamlit UI calling the same backend API.
- `tests/`, `benchmarks/`, `samples/`: automated checks, repeatable benchmark runner, sample input.

### Screenshots guidance

Run `streamlit run .\app.py`, upload a text or binary file, capture the initial detection/metrics view, then capture codec comparison and recent history after running the benchmark button. Add your own images under `docs/screenshots/` and link them here; screenshots are intentionally not fabricated or checked in.

## Testing and benchmarking

Run all tests with `python -m pytest -v`. The suite covers available codecs, empty/text/binary input, large data, modes, independent Zstandard frames, NDJSON, dictionary reuse, checksum/tampering, output limits, overwrite refusal, and archive round trips. Benchmark actual codec runs on the included sample:

```powershell
python .\benchmarks\run_benchmarks.py --output .\benchmark-results.json
python .\benchmarks\run_benchmarks.py .\path\to\large-file.bin --mode balanced
```

Results include compressed bytes, ratio (compressed/original), elapsed seconds, and MiB/s. One local run on Python 3.12.10 (Windows, included 1,626-byte sample, default 1 MiB chunk, balanced mode) produced:

| Codec     | Compressed bytes | Ratio | Time (s) | Throughput (MiB/s) |
| --------- | ---------------: | ----: | -------: | -----------------: |
| gzip      |              303 | 0.186 |  0.00418 |              0.371 |
| bz2       |              394 | 0.242 |  0.00457 |              0.339 |
| lzma      |              352 | 0.216 |  0.00654 |              0.237 |
| zstandard |              267 | 0.164 |  0.00401 |              0.387 |
| brotli    |              238 | 0.146 |  0.00503 |              0.308 |

These are tiny-input smoke measurements, not a general ranking; timer and initialization overhead dominate. Benchmark values depend on CPU, library versions, file type, cache state, and chunk size; run the command on representative target files for meaningful comparisons.

## DSA concepts and complexity

- **Streaming/chunk processing:** bounded working memory independent of file length; standard streaming codecs use $O(C)$ buffer memory for chunk size $C$ (plus codec state).
- **Independent frames and parallelism:** splitting input into $k$ chunks, compressing frames, then writing in order. Runtime is approximately $O(N/p)$ in an idealized $p$-worker model, with overhead and codec contention; buffered batch memory is $O(pC)$.
- **Entropy estimation:** a frequency table over the sample, $O(S + A)$ time and $O(A)$ space, where $S$ is sampled bytes and $A\le256$ byte values. Entropy is a heuristic only.
- **Checksum:** SHA-256 pass is $O(N)$ time with constant-sized digest state; compression already updates the hash while reading.
- **Compression/decompression:** codec-specific and data-dependent; commonly near-linear $O(N)$ time. High levels trade time and codec memory for possible size reduction. No universal worst-case ratio below 1 is promised.
- **Archive validation:** $O(M)$ path checks for $M$ entries, plus $O(N)$ bytes processed; output is streamed member-by-member under a configured aggregate limit.

## Limitations and safety notes

- The manifest is a sidecar and must accompany the compressed stream. The current default decompressor relies on it rather than guessing from magic bytes.
- Dictionary-compressed files require the same trained dictionary during decompression and verification; the manifest stores its ID, not the dictionary bytes.
- Parallel mode is available only for Zstandard. Independent frames may sacrifice some cross-chunk compression ratio.
- NDJSON mode validates neither schema nor JSON semantics beyond detection at present; frames are line-oriented when chunk boundaries permit.
- Inputs and outputs are not deleted. Output paths are protected by default, and decompression has a configurable expanded-size ceiling.
- A checksum detects accidental modification, but a sidecar checksum is not an authenticity signature: an attacker who can replace both files can replace the checksum too.
- Compression is not encryption. Do not treat a `.dfcdata` file as confidential.

## Future improvements

Add a self-contained container format, dictionary registry/embedding, resumable compression, cancellation/progress reporting, per-chunk checksums, richer archive metadata, memory benchmarking, and cross-version CI for Python 3.10+.

## Technical interview questions

1. **Why use streaming instead of reading the whole file?** It bounds application memory to chunks and codec state, so it can process large files without an $O(N)$ input buffer.
2. **Why store a manifest sidecar?** It records the decoder settings, original filename/size, frame metadata, dictionary ID, and checksum without inventing a proprietary codec wrapper.
3. **Why can independent Zstandard frames be decompressed in sequence?** The Zstandard format permits concatenated frames; the decoder is configured to read across frame boundaries, and frames are written in original order.
4. **What does entropy contribute to codec selection?** It is a lightweight estimate of byte unpredictability. High sample entropy often indicates limited remaining redundancy, but the sample can be unrepresentative and entropy is not a compression benchmark.
5. **How is archive path traversal prevented?** Member names are normalized and resolved under the destination root; absolute/traversal paths, links, and special entries are rejected before writing.
6. **What does SHA-256 verification prove?** It checks the decompressed bytes against the expected digest and size in the manifest; it does not authenticate who created the files.
7. **When does parallel compression help?** On large inputs when worker execution offsets scheduling and frame overhead; on small files or highly correlated data the overhead or lost cross-chunk context can make it slower/larger.
8. **Why keep codec selection heuristic rather than promise best compression?** Finding an optimal codec/level requires benchmarking every candidate, which itself costs time; heuristics provide a practical trade-off and the dashboard can measure actual alternatives.
