#!/usr/bin/env python3
"""Check the native calculus CLI against independent FLINT enclosures.

FLINT, SymPy and this Python process are test oracles only. Every result under
test comes from the separately executed Xcal binary (or its RV32 runner).
"""
import argparse
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import flint
import sympy as sp
from tools.target_status import target_exit
from tools.oracles.highprec import (
    Work,
    X,
    bounds,
    eval_expr,
    integrate,
    parse,
    root as reference_root,
)

FINITE = [
    ("1", "0", "1"),
    ("x^4", "-1", "2"),
    ("exp(-x*x)", "0", "1"),
    ("exp(-2*x*x+3*x-4)", "-2", "3"),
    ("exp(-3*(x+1)^2+2)", "-4", "2"),
    ("exp(-x*x)", "-30", "30"),
    ("exp(-x*x)", "10", "11"),
    ("exp(x*x)", "0", "1"),
    ("exp((x-x)*x)", "-1", "1"),
    ("sin(x*x)", "0", "3"),
    ("sin(x)", "0", "1"),
    ("cos(x)", "-1", "2"),
    ("exp(x)", "0.1", "0.9"),
    ("log(x)", "0.5", "2"),
    ("sqrt(x)", "1", "2"),
    ("atan(x)", "0", "1"),
    ("sinh(x)", "-1", "2"),
    ("cosh(x)", "-1", "1"),
    ("tanh(x)", "0", "1"),
    ("1/(1+x*x)", "0", "1"),
    ("exp(sin(x))*log(1+x*x)", "0", "1"),
    ("(exp(1e-100*x)-1)/1e-100", "0", "1"),
    ("1/(1+25*x*x)", "-1", "1"),
    ("x^4", "2", "-1"),
    ("asin(x)", "-0.5", "0.25"),
    ("asinh(x)", "-2", "-1"),
    ("sinc(x)", "-1", "2"),
    ("exprel(x)", "-1", "1"),
    ("-exp(x)", "0", "1"),
    ("abs(x)", "-1", "1"),
    ("3*exp(2*x-1)-sin(3*x+0.25)/7", "-0.2", "0.9"),
    ("cos(-3*x+1)+log(2*x+3)", "-0.5", "0.75"),
    ("sqrt(3*x+2)+atan(2*x-1)", "0", "1"),
    ("asin(0.25*x)+acos(0.5*x)", "-1", "1"),
    ("asinh(2*x-1)+acosh(3*x+2)", "0", "1"),
    ("atanh(x/3)+tanh(2*x+1)", "-1", "1"),
    ("sinh(2*x-1)+cosh(3*x+1)", "-1", "0.75"),
    ("1/(3*x-4)", "-2", "-1"),
    ("2/(3*x+2)^5", "0", "1"),
    ("(2*x+3)^(-3)", "0", "1"),
    ("1/cosh(7*x-2)^2", "0", "1"),
    ("3/cosh(5*x+1)^4", "-0.5", "0.75"),
    ("sech(3*x+1)^6", "-0.25", "1"),
    ("sech(-2*x+1)^8", "-1", "0.25"),
    ("sech(x)^4+1/cosh(3*x-1)^6", "1", "-1"),
    ("exp(0*x+1)", "0", "1"),
    ("3/(2*x*x+3*x+7)", "-2", "1"),
    ("3/(2*(x+0.75)^2+5.875)", "-2", "1"),
    ("1/((x^0+1)^3+x*x)", "-1", "2"),
    ("1/(x*x-1)", "2", "3"),
    ("1/(x*x+2*x+1)", "1", "2"),
    ("x*exp(-x)", "0", "3"),
    ("x^7*exp(-x)", "0", "12"),
    ("x^8*exp(-x)", "-2", "1"),
    ("(2*x+1)^7*exp(-3*x+2)", "-1", "2"),
    ("(3*x-2)^4*exp(2*x+1)", "-2", "1"),
    ("(2-3*x)^5*exp(4*x-1)", "-1", "2"),
    ("x^3*exp(0*x+1)", "-1", "2"),
    ("(x-x+2)^3*exp(2*x)", "-1", "1"),
]
POINTS = [
    ("gamma", "0"),
    ("li(x)", "0.25"),
    ("li(x)", "0.5"),
    ("li(x)", "1.4"),
    ("li(x)", "2"),
    ("sinc(x)", "0"),
    ("sinc(x)", "-2"),
    ("exprel(x)", "0"),
    ("exprel(x)", "-2"),
    ("exprel(x)", "0.125"),
    ("asin(x)", "-0.25"),
    ("acos(x)", "0.25"),
    ("acot(x)", "-0.25"),
    ("asinh(x)", "-3"),
    ("acosh(x)", "2"),
    ("atanh(x)", "-0.25"),
    ("asec(x)", "-2"),
    ("acsc(x)", "-2"),
    ("asech(x)", "0.5"),
    ("acsch(x)", "-2"),
    ("acoth(x)", "-2"),
    ("abs(x)", "-3"),
    ("root(x,5)", "-3"),
    ("cbrt(x)", "-8"),
    ("cbrt(x)", "0"),
]
NEGATIVE = [
    ["integrate", "sin(x)/cos(x)", "1", "2"],
    ["eval", "sqrt(x)", "-1"],
    ["eval", "log(x)", "-1"],
    ["eval", "atanh(x)", "1"],
    ["eval", "li(x)", "1"],
    ["eval", "root(x,2)", "-1"],
    ["eval", "root(x,0)", "1"],
    ["eval", "root(x,-3)", "0"],
    ["eval", "1/x", "0"],
    ["differentiate", "abs(x)", "0"],
    ["differentiate", "cbrt(x)", "0"],
    ["root", "1/x", "-1", "1"],
    ["root", "x*x+1", "-1", "1"],
    ["integrate", "1/x", "0", "1"],
    ["integrate", "1/(x*x)", "0", "1"],
    ["integrate", "1/x", "-1", "1"],
    ["integrate", "1/(2*x-1)", "0", "1"],
    ["integrate", "1/(2*x-1)^2", "0", "1"],
    ["integrate", "x/(1+x*x)", "-inf", "inf"],
    ["pv-infinity", "1/x"],
    ["pv-infinity", "1/(x*x)"],
    ["eval", "unknown(x)", "1"],
    ["eval", "x+", "1"],
]


def arguments():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--exe",
        type=Path,
        default=ROOT / "build/library-host" / ("xcal.exe" if os.name == "nt" else "xcal"),
    )
    parser.add_argument("--runner", type=Path, help="Run the executable through this RV32 emulator")
    parser.add_argument(
        "--runner-arg", action="append", default=[], help="Argument passed after the target ELF"
    )
    parser.add_argument("--bits", default="128,256,512")
    parser.add_argument("--output", type=Path, default=ROOT / "build/calculus-tests.json")
    parser.add_argument("--skip-tails", action="store_true")
    parser.add_argument("--timeout", type=float, default=240)
    return parser.parse_args()


def main():
    args = arguments()
    records = []
    command = ([str(args.runner.resolve())] if args.runner else []) + [str(args.exe.resolve())]
    command += args.runner_arg
    precision_list = [int(n) for n in args.bits.split(",")]
    source_names = [
        "CMakeLists.txt",
        "examples/calculus_command.c",
        "tools/test_calculus.py",
        "tools/target_status.py",
    ]
    source_names += [
        p.relative_to(ROOT).as_posix()
        for directory in ("src", "include")
        for p in sorted((ROOT / directory).rglob("*"))
        if p.suffix in (".c", ".h")
    ]
    report = dict(
        executable_sha256=hashlib.sha256(args.exe.read_bytes()).hexdigest(),
        runner_sha256=hashlib.sha256(args.runner.read_bytes()).hexdigest() if args.runner else None,
        flint_version=flint.__version__,
        requested_bits=precision_list,
        sources={n: hashlib.sha256((ROOT / n).read_bytes()).hexdigest() for n in source_names},
        results=records,
        passed=False,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)

    def save():
        args.output.write_text(json.dumps(report, indent=2) + "\n")

    def check(parameters, reference, bits, *, order=None, accuracy="mixed"):
        argv = [*parameters, str(bits)] + ([] if order is None else [str(order)])
        if accuracy != "mixed":
            argv.append("--" + accuracy)
        started = time.monotonic()
        process = subprocess.run(
            [*command, *argv], capture_output=True, text=True, timeout=args.timeout
        )
        assert process.returncode == 0, (argv, process.returncode, process.stdout, process.stderr)
        value = json.loads(process.stdout)
        assert value["guarantee"] == "enclosure", (argv, value)
        assert value["accuracy_goal"] == accuracy, (argv, value)
        lo, hi = Fraction(value["lower"]), Fraction(value["upper"])
        rl, rh = reference
        assert lo <= hi and lo <= rh and rl <= hi, (argv, value, str(rl), str(rh))
        # The much tighter independent ball must fit inside every nonzero-width
        # result. Exact results are checked against the containing oracle ball.
        if hi != lo:
            assert lo <= rl <= rh <= hi, (argv, value, str(rl), str(rh))
        if accuracy in ("relative", "both"):
            # Use the independent reference to ensure a tiny nonzero answer
            # cannot pass by returning a broad interval containing zero.
            if rl > 0 or rh < 0:
                assert not lo <= 0 <= hi, (argv, value, "unresolved nonzero answer")
                scale = min(abs(rl), abs(rh))
            else:
                assert lo == hi == rl == rh == 0, (argv, value, "relative zero")
                scale = Fraction(0)
            if accuracy == "both":
                scale = min(Fraction(1), scale)
        elif accuracy == "absolute":
            scale = Fraction(1)
        else:
            scale = min(Fraction(1), abs(lo), abs(hi)) if not lo <= 0 <= hi else Fraction(1)
        assert hi - lo <= scale / Fraction(2) ** bits, (argv, value, "requested accuracy")
        records.append(
            dict(
                arguments=argv,
                result=value,
                reference_lower=str(rl),
                reference_upper=str(rh),
                stderr=process.stderr,
                seconds=time.monotonic() - started,
            )
        )
        if len(records) % 32 == 0:
            save()
        print("CALCULUS_PASS", bits, " ".join(parameters), flush=True)
        return value

    for bits in precision_list:
        with flint.ctx.workprec(bits + 2000):
            tiny = flint.arb("1e-100")
            accuracy_cases = [
                (["eval", "x-0.1+1e-100", "0.1"], tiny, "both"),
                (["eval", "exp(x)-1", "1e-100"], tiny.expm1(), "relative"),
                (["integrate", "sin(x)+1e-100", "-1", "1"], 2 * tiny, "both"),
                (["differentiate", "cos(x)", "1e-100"], -tiny.sin(), "relative"),
                (["root", "x-1e-100", "0", "1e-99"], tiny, "both"),
                (["pv", "1e-100*x", "-1", "1", "0"], 2 * tiny, "both"),
                (["eval", "exp(x)", "1000"], flint.arb(1000).exp(), "absolute"),
                (["eval", "exp(x)", "1000"], flint.arb(1000).exp(), "relative"),
                (["integrate", "x", "-1", "1"], flint.arb(0), "both"),
                (["eval", "sin(x)+1e-100", "0"], tiny, "absolute"),
                (
                    ["integrate", "sin(x)+exp(-200-x*x)", "-10", "10"],
                    flint.arb.pi().sqrt() * flint.arb(-200).exp() * flint.arb(10).erf(),
                    "both",
                ),
                (
                    ["integrate", "(x+exp(-80))/(1+x*x)", "-2", "2"],
                    2 * flint.arb(-80).exp() * flint.arb(2).atan(),
                    "both",
                ),
                (
                    ["integrate", "cos(x)*(sin(x)+exp(-40))", "-1", "1"],
                    2 * flint.arb(-40).exp() * flint.arb(1).sin(),
                    "both",
                ),
                (["integrate", "(x+1)^2", "-1", "1"], flint.arb(8) / 3, "both"),
            ]
            for argv, value, accuracy in accuracy_cases:
                check(argv, bounds(value), bits, accuracy=accuracy)
            for x, expected in [("1e-100", 1), ("-1e-100", -1)]:
                check(["differentiate", "abs(x)", x], bounds(flint.arb(expected)), bits, order=1)
            check(
                ["differentiate", "log(x)", "1e-100"],
                bounds(1 / tiny),
                bits,
                order=1,
                accuracy="relative",
            )
            check(
                ["eval", "1/(x-1)", "1." + "0" * 79 + "1"],
                bounds(flint.arb("1e80")),
                bits,
                accuracy="relative",
            )
            # Keep the trigonometric substitution independent of any public
            # integrand. Include a nonmonotone change of variable.
            for expression, a, b in [
                ("cos(x)*exp(sin(x))", "-2", "5"),
                ("sin(x)/(3+4*cos(x)^2)", "1.25", "0.25"),
                ("sin(x)*cos(x)^4", "0.5", "1.25"),
            ]:
                a0, b0 = flint.arb(a), flint.arb(b)
                if expression.startswith("cos"):
                    value = b0.sin().exp() - a0.sin().exp()
                elif "/" in expression:
                    k = flint.arb(3).sqrt()
                    value = ((2 * a0.cos() / k).atan() - (2 * b0.cos() / k).atan()) / (2 * k)
                else:
                    value = (a0.cos() ** 5 - b0.cos() ** 5) / 5
                check(["integrate", expression, a, b], bounds(value), bits, accuracy="both")
        with flint.ctx.workprec(bits + 400):
            # Direct complex-ball integration at the actual decimal endpoints.
            # For each sliver the shift exceeds 2^-bits, so treating a+b
            # as exactly pi would fail containment.
            a = flint.arb("0.25")
            for sign in (-1, 1):
                stop = flint.arb.pi() - a + sign * flint.arb(2) ** (-(bits * 3 // 4))
                b = stop.str(bits // 3 + 60, radius=False)
                f = lambda z, analytic: (2 * z + 3) * z.sin() / (3 + 4 * z.cos() ** 2)
                ref = flint.acb.integral(f, a, flint.arb(b), use_heap=True)
                assert ref.imag.contains(0) and ref.real.rel_accuracy_bits() > bits + 100
                params = ["integrate", "(2*x+3)*sin(x)/(3+4*cos(x)^2)", "0.25", b]
                result = check(params, bounds(ref.real), bits, accuracy="both")
                assert result["panels"] == 0
            if bits == 128:
                # These look similar but neither permits affine reflection.
                for expression, integrand in [
                    ("sin(x)/(1+x*x+cos(x)^2)", lambda z, _: z.sin() / (1 + z * z + z.cos() ** 2)),
                    ("x*sin(x)/(2+cos(x))", lambda z, _: z * z.sin() / (2 + z.cos())),
                ]:
                    ref = flint.acb.integral(integrand, 0, flint.arb("3.14"), use_heap=True)
                    assert ref.imag.contains(0) and ref.real.rel_accuracy_bits() > bits + 100
                    check(["integrate", expression, "0", "3.14"], bounds(ref.real), bits)
            # Independent incomplete-gamma reference for the high-degree
            # family; no reference value enters the target executable.
            for degree, end in ((64, 100), (1000, 10000)):
                shape = flint.arb(degree + 1)
                reference = flint.arb(end).gamma_lower(shape)
                check(
                    ["integrate", f"x^{degree}*exp(-x)", "0", str(end)],
                    bounds(reference),
                    bits,
                    accuracy="relative",
                )
            for expression, a, b in FINITE:
                if expression == "abs(x)":
                    left, right = flint.arb(a), flint.arb(b)
                    check(
                        ["integrate", expression, a, b],
                        bounds((right * abs(right) - left * abs(left)) / 2),
                        bits,
                    )
                    continue
                reference = integrate(expression, a, b, digits=bits // 3 + 60).report
                check(
                    ["integrate", expression, a, b],
                    (
                        Fraction(reference["exact_lower_bound"]),
                        Fraction(reference["exact_upper_bound"]),
                    ),
                    bits,
                )
            for expression, x in POINTS:
                value = (
                    flint.arb(x).li()
                    if expression == "li(x)"
                    else eval_expr(
                        parse(expression), flint.acb(flint.arb(x)), False, Work(100000)
                    ).real
                )
                check(["eval", expression, x], bounds(value), bits)
            pi, one = flint.arb.pi(), flint.arb(1)
            cases = [
                (["integrate", "asin(x)", "0", "1"], pi / 2 - 1),
                (["integrate", "acos(x)", "0", "1"], one),
                (["pv", "exp(x)", "-1", "1", "0"], one.ei() - (-one).ei()),
                (["pv", "1", "-1", "3", "0"], flint.arb(3).log()),
                (["pv", "sin(x)", "-1", "1", "0"], 2 * one.si()),
                (["pv", "x^3+2*x+1", "-1", "3", "0"], flint.arb(28) / 3 + 8 + flint.arb(3).log()),
                (["pv", "1", "0.1", "0.9", "0.5"], flint.arb(0)),
                (["pv-infinity", "x/(1+x*x)"], flint.arb(0)),
                (["pv-infinity", "(1+x)/(1+x*x)"], pi),
                (["root", "cbrt(x)", "-1", "1"], flint.arb(0)),
                (["root", "x*x*x-2", "1", "2"], flint.arb(2).root(3)),
            ]
            for argv, value in cases:
                check(argv, bounds(value), bits)
            reference = reference_root("li(x)", "1.4", "1.5", digits=bits // 3 + 60).report
            check(
                ["root", "li(x)", "1.4", "1.5"],
                (
                    Fraction(reference["exact_lower_bound"]),
                    Fraction(reference["exact_upper_bound"]),
                ),
                bits,
            )
            for expression, x, order in [
                ("x^8", "0", 8),
                ("exp(x*x)", "0.25", 4),
                ("sin(x)*log(1+x)", "0.25", 3),
                ("atan(x)", "-0.25", 6),
                ("sqrt(x)", "2", 5),
                ("tanh(x)", "-0.25", 3),
            ]:
                derivative = sp.diff(parse(expression), X, order)
                value = eval_expr(derivative, flint.acb(flint.arb(x)), False, Work(100000)).real
                check(["differentiate", expression, x], bounds(value), bits, order=order)
            if not args.skip_tails:
                tails = [
                    ("exp(-x*x)", "0", "inf", pi.sqrt() / 2),
                    ("exp(-x*x)", "-inf", "inf", pi.sqrt()),
                    ("exp(-x)", "0", "inf", one),
                    ("exp(x)", "-inf", "0", one),
                    ("log(x)", "0", "1", -one),
                    ("1/sqrt(x)", "0", "1", 2 * one),
                    ("1/(1+x*x)", "0", "inf", pi / 2),
                    ("1/(1+x*x)", "inf", "0", -pi / 2),
                    ("sin(x*x)", "0", "inf", (pi / 8).sqrt()),
                    ("cos(x*x)", "0", "inf", (pi / 8).sqrt()),
                    ("sin(x)/x", "1", "inf", pi / 2 - one.si()),
                    ("cos(x)/x", "1", "inf", -one.ci()),
                    ("sin(x)/x", "-inf", "-1", pi / 2 - one.si()),
                    ("sin(1/x)/x", "0", "1", pi / 2 - one.si()),
                    ("cos(1/x)/x", "0", "1", -one.ci()),
                    ("sin(x)/x", "0", "inf", pi / 2),
                    ("sinc(x)", "0", "inf", pi / 2),
                ]
                for expression, a, b, value in tails:
                    check(["integrate", expression, a, b], bounds(value), bits)
    invalid_options = [
        ["eval", "x", "1", "64", "--relative", "--both"],
        ["eval", "x", "1", "64", "--estimate", "--certified"],
        ["differentiate", "x", "1", "64", "--estimate"],
    ]
    for argv in invalid_options + [params + ["64"] for params in NEGATIVE]:
        process = subprocess.run(
            [*command, *argv], capture_output=True, text=True, timeout=args.timeout
        )
        expected = 2 if argv in invalid_options or argv[1] in ("unknown(x)", "x+") else 4
        status = target_exit(process.returncode, process.stderr, args.runner)
        assert process.returncode != 0 and status == expected, (argv, process.stderr)
        assert not process.stdout.strip() and process.stderr, (
            argv,
            process.returncode,
            process.stdout,
            process.stderr,
        )
        records.append(
            dict(arguments=argv, rejected=True, stderr=process.stderr, returncode=status)
        )
    save()
    # Printed estimates must preserve the requested number of digits too.
    process = subprocess.run(
        [*command, "eval", "pi", "0", "128", "--estimate"],
        capture_output=True,
        text=True,
        timeout=args.timeout,
    )
    assert process.returncode == 0, process.stderr
    estimate = json.loads(process.stdout)
    assert estimate["guarantee"] == "estimate"
    with flint.ctx.workprec(384):
        lo, hi = bounds(flint.arb.pi())
        assert max(
            abs(Fraction(estimate["value"]) - lo), abs(Fraction(estimate["value"]) - hi)
        ) < Fraction(1, 2**125)
    records.append(dict(arguments=["eval", "pi", "0", "128", "--estimate"], result=estimate))
    report["passed"] = True
    save()
    print("NATIVE_CALCULUS_ALL_PASS", len(records), flush=True)


if __name__ == "__main__":
    main()
