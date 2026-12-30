"""Command-line interface for DFC."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from .compression import compress_file
from .decompression import decompress_file
from .dictionary import train_dictionary
from .errors import DFCError
from .verification import verify_file
from .strategy import CODECS, MODES

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="dfc", description="Dynamic File Compression Utility")
    sub = parser.add_subparsers(dest="command", required=True)
    compress = sub.add_parser("compress", help="compress a file and write its .dfc manifest")
    compress.add_argument("input"); compress.add_argument("-o", "--output")
    compress.add_argument("--mode", choices=MODES, default="auto"); compress.add_argument("--codec", choices=CODECS)
    compress.add_argument("--level", type=int); compress.add_argument("--chunk-size", type=int, default=1024 * 1024)
    compress.add_argument("--parallel", action="store_true"); compress.add_argument("--workers", type=int)
    compress.add_argument("--dictionary"); compress.add_argument("--overwrite", action="store_true")
    decompress = sub.add_parser("decompress", help="decompress using a .dfc manifest")
    decompress.add_argument("input"); decompress.add_argument("-o", "--output"); decompress.add_argument("--manifest")
    decompress.add_argument("--dictionary"); decompress.add_argument("--overwrite", action="store_true")
    decompress.add_argument("--max-output-size", type=int, default=20 * 1024**3)
    verify = sub.add_parser("verify", help="verify a compressed file against its manifest checksum")
    verify.add_argument("input"); verify.add_argument("--manifest"); verify.add_argument("--dictionary")
    verify.add_argument("--max-output-size", type=int, default=20 * 1024**3)
    train = sub.add_parser("train-dict", help="train a reusable Zstandard dictionary")
    train.add_argument("samples", nargs="+", help="at least two representative sample files")
    train.add_argument("-o", "--output", required=True); train.add_argument("--size", type=int, default=112640)
    train.add_argument("--overwrite", action="store_true")
    return parser

def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "compress":
            result = compress_file(args.input, args.output, mode=args.mode, codec=args.codec, level=args.level,
                                   chunk_size=args.chunk_size, parallel=args.parallel, workers=args.workers,
                                   dictionary_path=args.dictionary, overwrite=args.overwrite)
            print(json.dumps(result.__dict__, indent=2))
        elif args.command == "decompress":
            result = decompress_file(args.input, args.output, args.manifest, args.dictionary,
                                     args.overwrite, args.max_output_size)
            print(json.dumps(result.__dict__, indent=2))
        elif args.command == "verify":
            result = verify_file(args.input, args.manifest, args.dictionary, args.max_output_size)
            print(json.dumps(result.__dict__, indent=2))
            return 0 if result.valid else 1
        elif args.command == "train-dict":
            print(json.dumps(train_dictionary(args.samples, args.output, args.size, args.overwrite), indent=2))
        return 0
    except (DFCError, OSError, ValueError) as exc:
        print(f"dfc: error: {exc}", file=sys.stderr)
        return 2

if __name__ == "__main__":
    raise SystemExit(main())
