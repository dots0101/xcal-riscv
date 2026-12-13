#!/usr/bin/env python3
"""Verify the coupled calculus/linear-system example against analytic FLINT loads."""
import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
from flint import arb, ctx

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rational(value):
    m, e = value.man_exp()
    return Fraction(int(m)) * Fraction(2) ** int(e)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--runner-arg", action="append", default=[])
    parser.add_argument("--timeout", type=float, default=7200)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    ctx.prec = 256
    rows = []
    for k, source in [
        (3, "1"),
        (3, "exp(-x*x)"),
        (5, "exp(-x*x)"),
        (7, "x*x"),
        (5, "-exp(-x*x)"),
        (12, "exp(-x*x)"),
    ]:
        grid = 2**k

        def primitive(x):
            if source == "1":
                return x
            if source == "x*x":
                return x**3 / 3
            sign = -1 if source.startswith("-") else 1
            return sign * arb.pi().sqrt() * x.erf() / 2

        reference = arb(0)
        for j in range(1, grid):
            left, right = arb(2 * j - 1) / (2 * grid), arb(2 * j + 1) / (2 * grid)
            # Exact inverse of tridiag(-1,2,-1), center row.
            reference += min(j, grid - j) * (primitive(right) - primitive(left)) / (2 * grid)
        command = ([str(args.runner.resolve())] if args.runner else []) + [
            str(args.exe.resolve()),
            *args.runner_arg,
            str(k),
            source,
        ]
        process = subprocess.run(command, capture_output=True, text=True, timeout=args.timeout)
        assert process.returncode == 0, (command, process.stderr)
        value = json.loads(process.stdout)
        center = Fraction(value["center_temperature"])
        # JSON round trips the binary64 numbers, not their printed decimal approximations.
        error = Fraction(value["discrete_forward_error_upper"])
        lower, upper = rational(reference.lower()), rational(reference.upper())
        assert value["unknowns"] == grid - 1 and 0 <= error < Fraction(1, 10**8)
        assert center - error <= lower <= upper <= center + error, (value, str(reference))
        rows.append(
            dict(
                arguments=[str(k), source],
                result=value,
                reference_lower=str(lower),
                reference_upper=str(upper),
                stdout=process.stdout,
                stderr=process.stderr,
            )
        )
    report = dict(
        passed=True,
        executable_sha256=digest(args.exe),
        runner_sha256=digest(args.runner) if args.runner else None,
        sources={
            name: digest(ROOT / name)
            for name in ("examples/heat_pipeline.c", "tools/test_heat_pipeline.py")
        },
        records=rows,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.with_suffix(args.exe.suffix).write_bytes(args.exe.read_bytes())
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print("HEAT_PIPELINE_PASS", len(rows), flush=True)


if __name__ == "__main__":
    main()
