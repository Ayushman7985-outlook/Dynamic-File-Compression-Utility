"""Run actual codec benchmarks for a file and save JSON results."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from dfc.benchmark import benchmark_file

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", default=str(Path(__file__).parents[1] / "samples" / "sample.txt"))
    parser.add_argument("--output", default="benchmark-results.json")
    parser.add_argument("--mode", default="balanced", choices=["auto", "fast", "balanced", "max", "archive", "ndjson"])
    args = parser.parse_args()
    results = benchmark_file(args.input, mode=args.mode)
    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps({"input": str(Path(args.input)), "mode": args.mode, "results": results}, indent=2), encoding="utf-8")
    print(json.dumps(results, indent=2))
    print(f"Saved {output}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
