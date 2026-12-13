#!/usr/bin/env python3
"""Measure the first departures from the two Borwein sinc plateaus with Xcal.

The CLI integrates a polynomial cross section of the Fourier volume for
each nonempty suffix. See docs/BORWEIN.md for the change of variables.
"""

import argparse
import csv
import json
import math
import subprocess
from fractions import Fraction
from pathlib import Path

BITS = 640


def corner_terms(excess, widths):
    """Visit just the faces that intersect the corner, in inclusion-exclusion order."""
    for i, width in enumerate(widths):
        if width >= excess:
            break  # The remaining widths are at least this large.
        remaining = excess - width
        yield f"-({remaining})"
        for term in corner_terms(remaining, widths[i + 1 :]):
            yield ("+" if term[0] == "-" else "-") + term[1:]


def cross_section(a, odds):
    """Return an expression to integrate on [0,1]. The CLI computes all powers."""
    n = len(odds)
    widths = [Fraction(2, k) for k in reversed(odds)]
    excess = sum(widths) / 2 - a
    # Keep the positive part in the expression, even on the plateau.
    first = f"(({excess}+abs({excess}))/2)^{n}"
    faces = "".join(f"{term}^{n}" for term in corner_terms(excess, widths))
    scale = Fraction(2, math.factorial(n - 1)) / math.prod(widths)
    return f"pi/{2*a}*(1-({scale})*({first}{faces})*x^{n-1})"


def integrate(exe, a, odds):
    if odds:
        expression, upper = cross_section(a, odds), "1"
    else:
        expression, upper = ("sinc(x)" if a == 1 else "cos(x)*sinc(x)"), "inf"
    cmd = [str(exe), "integrate", expression, "0", upper, str(BITS), "--both"]
    result = json.loads(subprocess.check_output(cmd, text=True, timeout=60))
    if result["guarantee"] != "enclosure" or result["accuracy_goal"] != "both":
        raise ValueError(result)
    lo, hi = Fraction(result["lower"]), Fraction(result["upper"])
    if not 0 < lo <= hi or (hi - lo) * (1 << BITS) > min(lo, 1):
        raise ValueError(result)
    return result["lower"], result["upper"]


def series(exe, a):
    """Stop three odd denominators after the first disjoint enclosure."""
    odds = []
    first = None
    while first is None or len(odds) <= first + 3:
        lower, upper = integrate(exe, a, odds)
        lo, hi = Fraction(lower), Fraction(upper)
        if not odds:
            base_lo, base_hi = lo, hi
        if hi < base_lo:
            if first is None:
                first = len(odds)
            # Subtract as rationals. Converting the two integrals to double
            # first would obliterate the difference in the cosine experiment.
            gap = f"{float(1 - (lo + hi) / (base_lo + base_hi)):.12e}"
        elif lo <= base_hi:
            gap = "overlap"
        else:
            raise ArithmeticError("Integral above its Fourier volume bound")
        yield ("plain" if a == 1 else "cos", 2 * len(odds) + 1, gap, lower, upper)
        if len(odds) >= 59:
            if first is None or len(odds) < first + 3:
                raise ArithmeticError("Expected four resolved departures by denominator 119")
            return
        odds.append(2 * len(odds) + 3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True, help="path to the Xcal CLI")
    parser.add_argument("--csv", type=Path, help="write every enclosure and relative gap")
    args = parser.parse_args()
    rows = []
    for a in (1, 2):
        group = list(series(args.exe.resolve(), a))
        rows.extend(group)
        print(f"Plateau pi/{2*a}    last denominator    relative deficit")
        for family, denominator, gap, _, _ in group[-5:]:
            print(f"{family:18s}{denominator:12d}    {gap}")
    if args.csv:
        with args.csv.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream, lineterminator="\n")
            writer.writerow(["family", "denominator", "relative_deficit", "lower", "upper"])
            writer.writerows(rows)


if __name__ == "__main__":
    main()
