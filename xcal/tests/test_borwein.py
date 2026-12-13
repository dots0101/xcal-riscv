"""Check every Borwein result using integer finite differences and rational pi bounds."""

import argparse
import csv
import json
import math
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from generate_constants import atan_inverse


def deficit(a, odds):
    """Volume outside [-a,a], on an integer lattice with a common denominator."""
    if not odds:
        return Fraction(0)
    unit = math.lcm(*odds)
    radii = [unit // k for k in odds]
    n = len(radii)

    def difference(i, t):
        if t <= 0:
            return 0
        if i == n:
            return t**n
        return difference(i + 1, t) - difference(i + 1, t - 2 * radii[i])

    corner = difference(0, sum(radii) - a * unit)
    return Fraction(2 * corner, math.factorial(n) * math.prod(2 * r for r in radii))


def check_table(path):
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    low5, high5 = atan_inverse(5)
    low239, high239 = atan_inverse(239)
    pi = (16 * low5 - 4 * high239, 16 * high5 - 4 * low239)
    assert len(rows) == 71
    for family, a, first, group in (("plain", 1, 15, rows[:11]), ("cos", 2, 113, rows[11:])):
        for n, row in enumerate(group):
            k = 2 * n + 1
            assert (row["family"], int(row["denominator"])) == (family, k)
            gap = deficit(a, range(3, k + 1, 2))
            assert (gap == 0) == (k < first)
            if gap:
                assert row["relative_deficit"] == f"{float(gap):.12e}"
            else:
                assert row["relative_deficit"] == "overlap"
            coefficient = (1 - gap) / (2 * a)
            lo, hi = Fraction(row["lower"]), Fraction(row["upper"])
            assert lo <= pi[0] * coefficient <= pi[1] * coefficient <= hi, (family, k)
            assert (hi - lo) * (1 << 640) <= min(1, lo)
            if gap:
                assert hi < pi[0] / (2 * a)
    print("BORWEIN_BOUNDS_PASS", len(rows))


def check_products(exe):
    # Exercise the original sinc products independently of the Fourier reduction.
    from flint import arb, ctx

    with ctx.workprec(384):
        x = arb(5) / 4
        for cosine, stop in ((False, 21), (True, 119)):
            factors = ["cos(x)"] if cosine else []
            reference = x.cos() if cosine else arb(1)
            for k in range(1, stop + 1, 2):
                factors.append(f"sinc(x/{k})")
                reference *= (x / k).sin() / (x / k)
                cmd = [str(exe), "eval", "*".join(factors), "1.25", "128", "--both"]
                result = json.loads(subprocess.check_output(cmd, text=True, timeout=30))
                assert Fraction(result["lower"]) <= Fraction(str(reference.lower().fmpq()))
                assert Fraction(str(reference.upper().fmpq())) <= Fraction(result["upper"])
    print("BORWEIN_PRODUCTS_PASS", 71)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, help="also evaluate the original sinc products")
    parser.add_argument("--csv", type=Path, default=ROOT.parent / "docs/BORWEIN.csv")
    args = parser.parse_args()
    check_table(args.csv)
    if args.exe:
        check_products(args.exe.resolve())
