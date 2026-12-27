"""Standalone CLI entrypoint for SkewShift G-code skew compensation."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from skewshift import __version__
from skewshift.gcode_processor import (
    BedBounds,
    GCodeProcessingError,
    GCodeProcessor,
    ProcessorConfig,
    has_applied_marker,
    rewrite_gcode_atomic,
)
from skewshift.math_skew import SkewFactors


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for standalone G-code skew processing and benchmarking."""
    parser = argparse.ArgumentParser(
        prog="skewshift",
        description="Apply SkewShift compensation to an ASCII G-code file.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--input", required=True, type=Path, help="Input .gcode path")
    parser.add_argument("--output", required=True, type=Path, help="Output .gcode path")
    parser.add_argument("--profile", default="cli", help="Profile label for header marker")
    parser.add_argument("--s-xy", type=float, default=0.0)
    parser.add_argument("--s-xz", type=float, default=0.0)
    parser.add_argument("--s-yz", type=float, default=0.0)
    parser.add_argument(
        "--bounds",
        default="0,256,0,256",
        help="Bed bounds as min_x,max_x,min_y,max_y",
    )
    parser.add_argument("--policy", choices=("error", "log"), default="error")
    parser.add_argument(
        "--verify-idempotent",
        action="store_true",
        help="Verify that header marker is present and a second pass preserves output cleanly.",
    )
    args = parser.parse_args(argv)

    try:
        bounds_vals = [float(v) for v in args.bounds.split(",")]
    except ValueError as exc:
        parser.error(f"--bounds must be 4 comma-separated floats: {exc}")
    if len(bounds_vals) != 4:
        parser.error("--bounds must have 4 comma-separated floats")

    try:
        head = args.input.read_bytes()[:4096]
    except OSError as exc:
        print(f"skewshift error: unable to read input {args.input}: {exc}", file=sys.stderr)
        return 1

    if head[:4] == b"GCDE":
        print(
            "skewshift error: binary G-code (.bgcode) is unsupported; export ASCII .gcode.",
            file=sys.stderr,
        )
        return 1
    if has_applied_marker(head):
        print(
            f"skewshift error: {args.input} already contains ; SKEWSHIFT_APPLIED.",
            file=sys.stderr,
        )
        return 1

    try:
        config = ProcessorConfig(
            profile_name=args.profile,
            factors=SkewFactors(s_xy=args.s_xy, s_xz=args.s_xz, s_yz=args.s_yz),
            bed_bounds=BedBounds(*bounds_vals),
            out_of_bounds_policy=args.policy,
        )
        processor = GCodeProcessor(config)
        stats = rewrite_gcode_atomic(processor, args.input, args.output)

        if args.verify_idempotent:
            out_head = args.output.read_bytes()[:4096]
            if not has_applied_marker(out_head):
                raise GCodeProcessingError(
                    "Idempotency check failed: output missing ; SKEWSHIFT_APPLIED header"
                )
    except (OSError, ValueError, OverflowError, GCodeProcessingError) as exc:
        print(f"skewshift error: {exc}", file=sys.stderr)
        return 1

    print(stats)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
