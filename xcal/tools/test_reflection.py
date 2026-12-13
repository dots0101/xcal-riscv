#!/usr/bin/env python3
"""Direct complex-ball integration across shifted and reversed reflection points."""

import argparse
import json
import subprocess
from fractions import Fraction
from pathlib import Path

from flint import acb, arb, ctx


def check(exe, bits, a, shift, parameters):
    m, n, p, q = parameters
    expr = f"({m}*x+{n})*sin(x)/({p}+{q}*cos(x)^2)"
    endpoint = arb.pi() - arb(a) + shift * arb(2) ** (-3 * bits // 4)
    b = endpoint.str(bits // 3 + 50, radius=False)

    def direct(z, analytic):
        # Meromorphic, with poles excluded by interval division.
        return (m * z + n) * z.sin() / (p + q * z.cos() ** 2)

    oracle = acb.integral(direct, arb(a), arb(b), use_heap=True)
    assert oracle.imag.contains(0) and oracle.real.rel_accuracy_bits() > bits + 64
    left, right = (
        Fraction(str(bound.fmpq())) for bound in (oracle.real.lower(), oracle.real.upper())
    )
    command = [str(exe), "integrate", expr, a, b, str(bits), "--both"]
    result = json.loads(subprocess.check_output(command, text=True, timeout=60))
    lo, hi = Fraction(result["lower"]), Fraction(result["upper"])
    assert result["guarantee"] == "enclosure" and result["accuracy_goal"] == "both"
    assert result["precision_bits"] == bits and lo <= left <= right <= hi, command
    assert lo * hi > 0 and (hi - lo) * (1 << bits) <= min(1, abs(lo), abs(hi)), command
    return result["panels"] == 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    exe = parser.parse_args().exe.resolve()
    with ctx.workprec(512):
        runs = [
            check(exe, bits, a, shift, params)
            for bits in (96, 192)
            for a in ("-4", "-0.75", "0.375", "2.5")
            for shift in (-1, 1)
            for params in ((1, 1, 1, 1), (-3, 1, 2, 5), (7, 2, 4, 3))
        ]
    assert all(runs), "A reflection case fell back to panel quadrature"
    print("REFLECTION_PASS", len(runs))


if __name__ == "__main__":
    main()
