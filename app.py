"""Streamlit testing dashboard backed by the DFC library."""
from __future__ import annotations
import json
from pathlib import Path
import tempfile
import time
import plotly.express as px
import streamlit as st
from dfc import analyze_file, compress_file, decompress_file, verify_file
from dfc.benchmark import benchmark_file
from dfc.strategy import CODECS, MODES

st.set_page_config(page_title="DFC | Compression Lab", page_icon="🗜️", layout="wide")
st.markdown("""
<style>
:root { --ink:#17263c; --muted:#64748b; --accent:#2764e7; }
.block-container { padding-top: 2rem; max-width: 1320px; }
[data-testid="stMetric"] { background:linear-gradient(135deg,#f6f9ff,#eef4ff); border:1px solid #dce7fb; padding:16px; border-radius:14px; }
.hero { padding:1.4rem 1.7rem; background:linear-gradient(115deg,#142b52,#2867dc); border-radius:18px; color:white; margin-bottom:1rem; }
.hero h1 { margin:0; color:white; } .hero p { opacity:.86; margin:.4rem 0 0; }
</style>
<div class="hero"><h1>Dynamic File Compression Utility</h1><p>Measure real lossless compression, verify integrity, and compare codecs on your own files.</p></div>
""", unsafe_allow_html=True)

if "workdir" not in st.session_state:
    st.session_state.workdir = tempfile.TemporaryDirectory(prefix="dfc-dashboard-")
if "history" not in st.session_state:
    st.session_state.history = []
workdir = Path(st.session_state.workdir.name)

with st.sidebar:
    st.header("Compression settings")
    mode = st.selectbox("Mode", MODES, index=0, help="Auto selects a strategy; NDJSON stores line-aware independent Zstandard frames.")
    codec_choice = st.selectbox("Codec", ["Automatic"] + list(CODECS))
    codec = None if codec_choice == "Automatic" else codec_choice
    level = st.number_input("Level (codec default)", min_value=0, max_value=22, value=0,
                            help="Set to 0 to use the selected mode's recommended level.")
    chunk_kib = st.select_slider("Chunk size", options=[64, 256, 512, 1024, 2048, 4096], value=1024, format_func=lambda n: f"{n} KiB")
    parallel = st.checkbox("Parallel independent Zstandard frames", value=False)
    overwrite = st.checkbox("Allow replacing generated output", value=True)

uploaded = st.file_uploader("Choose a file to test", type=None)
if uploaded:
    source_path = workdir / Path(uploaded.name).name
    source_path.write_bytes(uploaded.getvalue())
    analysis = analyze_file(source_path)
    with st.expander("Detected file properties", expanded=False):
        st.json(analysis.to_dict())
    col1, col2, col3 = st.columns(3)
    col1.metric("Original size", f"{source_path.stat().st_size:,} bytes")
    col2.metric("Detected content", analysis.content_kind.title())
    col3.metric("Entropy", f"{analysis.entropy_bits_per_byte:.2f} bits/byte")
    action1, action2, action3 = st.columns(3)
    compress_clicked = action1.button("Compress", type="primary", width="stretch")
    decompress_clicked = action2.button("Decompress", width="stretch")
    verify_clicked = action3.button("Verify SHA-256", width="stretch")
    compressed_path = workdir / f"{source_path.name}.dfcdata"
    manifest_path = Path(f"{compressed_path}.dfc")

    if compress_clicked:
        try:
            with st.spinner("Compressing with the selected backend strategy…"):
                result = compress_file(source_path, compressed_path, mode=mode, codec=codec,
                                       level=level or None, chunk_size=chunk_kib * 1024,
                                       parallel=parallel, overwrite=overwrite)
            st.session_state.last_compressed = str(compressed_path)
            st.session_state.history.insert(0, {"file": uploaded.name, "codec": result.codec,
                "mode": result.mode, "ratio": result.compression_ratio, "seconds": result.elapsed_seconds,
                "throughput": result.throughput_mib_s, "original": result.original_size,
                "compressed": result.compressed_size})
            a, b, c, d = st.columns(4)
            a.metric("Compressed size", f"{result.compressed_size:,} bytes")
            b.metric("Size ratio", f"{result.compression_ratio:.3f}×", delta=f"{(1-result.compression_ratio)*100:.1f}% size change")
            c.metric("Execution time", f"{result.elapsed_seconds:.3f} s")
            d.metric("Throughput", f"{result.throughput_mib_s:.2f} MiB/s")
            st.success(f"Compressed with {result.codec}; SHA-256: {result.sha256}")
            st.download_button("Download compressed file", compressed_path.read_bytes(), file_name=compressed_path.name)
            st.download_button("Download .dfc manifest", manifest_path.read_bytes(), file_name=manifest_path.name)
        except Exception as exc:
            st.error(f"Compression failed: {exc}")

    prior_compressed = Path(st.session_state.get("last_compressed", str(compressed_path)))
    if decompress_clicked:
        if not prior_compressed.exists() or not Path(f"{prior_compressed}.dfc").exists():
            st.warning("Compress a file first, or place its .dfcdata and matching .dfc manifest in this session.")
        else:
            try:
                restored = workdir / f"restored-{source_path.name}"
                result = decompress_file(prior_compressed, restored, overwrite=True)
                st.success(f"Decompressed {result.bytes_written:,} bytes using {result.codec}.")
                st.download_button("Download decompressed file", restored.read_bytes(), file_name=f"restored-{uploaded.name}")
            except Exception as exc:
                st.error(f"Decompression failed: {exc}")
    if verify_clicked:
        try:
            result = verify_file(prior_compressed)
            (st.success if result.valid else st.error)(f"{result.message}. SHA-256: {result.actual_sha256}")
        except Exception as exc:
            st.error(f"Verification failed: {exc}")

    st.divider()
    st.subheader("Live codec comparison")
    st.caption("Each bar is measured by running the actual codec against the uploaded file; unavailable codecs are reported rather than simulated.")
    if st.button("Benchmark all codecs", width="content"):
        with st.spinner("Running real codec benchmarks…"):
            st.session_state.benchmark = benchmark_file(source_path, mode="balanced")
    benchmark = st.session_state.get("benchmark")
    if benchmark:
        good = [row for row in benchmark if row["available"]]
        if good:
            plot_col, table_col = st.columns([1.25, 1])
            chart_data = [{"Codec": row["codec"], "Compressed bytes": row["compressed_size"],
                           "Ratio": row["compression_ratio"], "Seconds": row["elapsed_seconds"]} for row in good]
            plot_col.plotly_chart(px.bar(chart_data, x="Codec", y="Compressed bytes", color="Codec", title="Measured compressed size"), width="stretch")
            table_col.dataframe(chart_data, width="stretch", hide_index=True)
        unavailable = [row for row in benchmark if not row["available"]]
        if unavailable:
            st.info("Unavailable/failed codecs: " + "; ".join(f"{row['codec']}: {row['error']}" for row in unavailable))

if st.session_state.history:
    st.divider()
    st.subheader("Recent testing history")
    st.dataframe(st.session_state.history[:20], width="stretch", hide_index=True)
