#!/usr/bin/env python3
"""Run the 15 original Algorithm 748 problem families and all Boost parameters.

Independent FLINT bisection supplies reference root enclosures. The flat and
piecewise families use explicitly recorded sign-preserving normalizations;
they are not counted as evaluations of the original clamped functions.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import subprocess
import time

from oracles.highprec import X, Work, eval_expr, parse
from test_public_modes import rational


def cases():
    rows = []

    def add(family, parameter, expression, a, b, exact=None, normalization=None):
        rows.append(
            dict(
                family=family,
                parameter=parameter,
                expression=expression,
                a=str(a),
                b=str(b),
                exact=exact,
                normalization=normalization,
            )
        )

    add(1, None, "sin(x)-x/2", "1.57", "3.14")
    expression = "-2*(" + "+".join(f"{(2*i-5)**2}/(x-{i*i})^3" for i in range(1, 21)) + ")"
    for i in range(1, 11):
        add(2, i, expression, f"{i*i}.000000001", f"{(i+1)**2-1}.999999999")
    for a, b in ((-40, -1), (-100, -2), (-200, -3)):
        add(3, [a, b], f"{a}*x*exp({b}*x)", -9, 31, "0")
    for a in ("0.2", "1"):
        for n in range(4, 13, 2):
            add(4, [a, n], f"x^{n}-{a}", 0, 5)
    for n in range(8, 15, 2):
        add(4, ["1", n], f"x^{n}-1", "-0.95", "4.05", "1")
    add(5, None, "sin(x)-0.5", 0, "1.5")
    for n in (*range(1, 6), *range(20, 101, 20)):
        add(6, n, f"2*x*exp(-{n})-2*exp(-{n}*x)+1", 0, 1)
    for n in (5, 10, 20):
        add(7, n, f"{1+(1-n)**2}*x-(1-{n}*x)^2", 0, 1)
    for n in (2, 5, 10, 15, 20):
        add(8, n, f"x*x-(1-x)^{n}", 0, 1)
    for n in (1, 2, 4, 5, 8, 15, 20):
        add(9, n, f"{1+(1-n)**4}*x-(1-{n}*x)^4", 0, 1)
    for n in (1, 5, 10, 15, 20):
        add(10, n, f"exp(-{n}*x)*(x-1)+x^{n}", 0, 1)
    for n in (2, 5, 15, 20):
        add(11, n, f"({n}*x-1)/({n-1}*x)", "0.01", 1)
    for n in (*range(2, 7), *range(7, 34, 2)):
        add(12, n, f"x^(1/{n})-{n}^(1/{n})", 1, 100, str(n))
    add(
        13,
        None,
        "x",
        -1,
        4,
        "0",
        normalization="The prescribed continuous extension of x*exp(-1/x^2) has exactly the zeros and signs of x: exp(-1/x^2)>0 for x!=0, and the extension is zero at x=0. Removing that positive factor prevents numerical underflow; the whole original bracket is retained.",
    )
    for n in range(1, 41):
        add(
            14,
            n,
            f"({n}/20)*(x/1.5+sin(x)-1)",
            -10000,
            "1.57",
            normalization="Continue the positive branch to x<0. It remains strictly negative there: on [-pi,0), sin(x)<=0; below -pi, x/1.5+sin(x)-1<0. Thus the continuation has the same zeros and signs as the prescribed negative constant branch.",
        )
    for n in (*range(20, 41), *range(100, 1001, 100)):
        add(
            15,
            n,
            f"{(n+1)*500}*x-log(1.859)",
            -10000,
            "0.0001",
            normalization="Continue the exponential between the two clamps, then use monotonicity of log: sign(exp(c*x)-1.859)=sign(c*x-log(1.859)). Below zero this is negative; above d=0.002/(n+1) it is positive. This keeps the original bracket and computes log(1.859) on target, while avoiding underflow in a saturated branch.",
        )
    for i, row in enumerate(rows):
        row["id"] = i
    return rows


def reference(case, bits):
    from flint import acb, arb

    if case["exact"] is not None:
        return arb(case["exact"])
    expression = parse(case["expression"])
    work = Work(1000000)
    a, b = Fraction(case["a"]), Fraction(case["b"])

    def value(x):
        return eval_expr(expression, acb(arb(x.numerator) / x.denominator), False, work).real

    fa = value(a)
    assert fa < 0 or fa > 0
    left_negative = fa < 0
    fb = value(b)
    assert fb > 0 if left_negative else fb < 0
    for _ in range(bits + 384):
        mid = (a + b) / 2
        fm = value(mid)
        if fm.is_zero():
            return arb(mid.numerator) / mid.denominator
        assert fm < 0 or fm > 0, (case, fm)
        if (fm < 0) == left_negative:
            a = mid
        else:
            b = mid
        if b - a < min(Fraction(1), abs(a), abs(b)) / 2 ** (bits + 160):
            break
    else:
        raise ValueError("Reference did not converge")
    mid = (a + b) / 2
    radius = (b - a) / 2
    return arb(
        arb(mid.numerator) / mid.denominator, (arb(radius.numerator) / radius.denominator).upper()
    )


def main():
    from flint import ctx

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--runner-arg", action="append", default=[])
    parser.add_argument("--bits", default="128")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = dict(
        source="https://github.com/boostorg/math/blob/boost-1.93.0/test/test_toms748_solve.cpp",
        scope="All original Algorithm 748 families 1..15 and their parameter/bracket instances; Boost's later inverse-gamma/inverse-beta functions are separate extensions.",
        programs={
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (args.exe, *([args.runner] if args.runner else []))
        },
        cases=[],
    )
    jobs = []
    for bits in map(int, args.bits.split(",")):
        ctx.prec = max(512, bits + 320)
        for case in cases():
            expected = reference(case, bits)
            jobs.append((bits, case, (rational(expected.lower()), rational(expected.upper()))))

    def run(job):
        bits, case, (rl, rh) = job
        absolute = case["exact"] == "0"
        command = [str(args.runner)] if args.runner else []
        command += [
            str(args.exe),
            "root",
            case["expression"],
            case["a"],
            case["b"],
            str(bits),
            "--absolute" if absolute else "--both",
        ]
        if args.runner:
            command[2:2] = args.runner_arg
        row = dict(case, bits=bits, command=command, reference=[str(rl), str(rh)])
        started = time.monotonic()
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=args.timeout)
            row.update(exit_code=proc.returncode, stderr=proc.stderr)
            if proc.returncode:
                raise ValueError(proc.stderr)
            text = proc.stdout
            result = json.loads(text[text.find("{") : text.rfind("}") + 1])
            row["result"] = result
            low, high = Fraction(result["lower"]), Fraction(result["upper"])
            assert low <= rl <= rh <= high
            assert (
                high - low <= (1 if absolute else min(Fraction(1), abs(low), abs(high))) / 2**bits
            )
            row["passed"] = True
        except (ValueError, AssertionError, subprocess.TimeoutExpired) as error:
            row.update(passed=False, error=str(error))
        row["host_seconds"] = time.monotonic() - started
        print(
            "TOMS748",
            case["id"],
            case["family"],
            bits,
            row["passed"],
            round(row["host_seconds"], 3),
            flush=True,
        )
        return row

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(run, job) for job in jobs]):
            report["cases"].append(future.result())
            report["cases"].sort(key=lambda r: (r["bits"], r["id"]))
            args.output.write_text(json.dumps(report, indent=2) + "\n")
    if not all(r["passed"] for r in report["cases"]):
        raise SystemExit(1)
    report["passed"] = True
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
