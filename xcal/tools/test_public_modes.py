#!/usr/bin/env python3
"""Run every primary QUADPACK problem against independent analytic enclosures."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
CORPUS = ROOT / "data/quadpack.json"
# p/q, r/s and regular factor x^k*exp(z*x); imaginary z selects its imaginary part.
WEIGHTS = [
    (-1, 2, 0, 1, 0, 0),
    (0, 1, -1, 3, 0, 0),
    (-1, 3, -1, 5, 0, 0),
    (-2, 6, -2, 10, 0, 0),
    (2, 3, 3, 4, 0, 0),
    (3, 1, 4, 1, 0, 0),
    (0, 1, 0, 1, 0, 0),
    (-19, 20, 0, 1, 2, 0),
    (-1, 4, -11, 20, 2, "0.5"),
    (-1, 2, -1, 2, 0, "10i"),
    (-11, 20, -1, 4, 3, "-0.75"),
    (1, 3, -1, 2, 0, 1),
]


def rational(value):
    mantissa, exponent = value.man_exp()
    return Fraction(int(mantissa)) * Fraction(2) ** int(exponent)


def reference(name):
    from flint import acb, arb

    pi = arb.pi()
    if name.startswith("automatic_"):
        name = name[len("automatic_") :]
    if name.startswith("weight_"):
        p, q, r, s, degree, frequency = WEIGHTS[int(name[7:])]
        a, b = 1 + degree + arb(p) / q, 1 + arb(r) / s
        if not frequency and b == 1:
            return arb(q) / (q * (1 + degree) + p)
        if not frequency and a == 1:
            return arb(s) / (s + r)
        beta = a.gamma() * b.gamma() / (a + b).gamma()
        if str(frequency).endswith("i"):
            return beta * acb(0, str(frequency)[:-1]).hypgeom_1f1(a, a + b).imag
        return beta * arb(frequency).hypgeom_1f1(a, a + b)
    if name in ("odd_polynomial_phase", "odd_hyperbolic", "odd_gaussian_tail"):
        return arb(0)
    if name == "even_reversed":
        return -2 * arb(1).sin()
    if name == "qag":
        return 2 / arb(3).sqrt()
    if name == "qagi":
        return arb(2).sqrt() * pi * arb(2).log()
    if name == "qagp":
        a, c, d = arb(1) / 7, arb(1) / 3, arb(11) / 21
        alpha, beta = arb(1) / 4, arb(11) / 20
        left = d ** (-beta) * a ** (1 - alpha) / (1 - alpha)
        left *= (-a / d).hypgeom_2f1(beta, 1 - alpha, 2 - alpha)
        middle = d ** (1 - alpha - beta)
        middle *= (1 - alpha).gamma() * (1 - beta).gamma() / (2 - alpha - beta).gamma()
        right = d ** (-alpha) * c ** (1 - beta) / (1 - beta)
        right *= (-c / d).hypgeom_2f1(alpha, 1 - beta, 2 - beta)
        return left + middle + right
    if name == "qags":
        return arb(2)
    if name == "qawc":
        return ((arb(1) / 3).log() - 100 * arb(100).atan()) / arb("0.2501")
    if name == "qawf":
        return (29 * pi).sqrt() - (21 * pi).sqrt()
    if name == "qawo":
        c = acb(-1, 10)
        return ((arb.const_euler() + c.log() - c.ei()) / c).real
    if name == "qaws":
        return pi * arb(5).sin() * arb(5).bessel_j(0)
    if name == "qng":
        imaginary = acb(0, 1)

        def primitive(x):
            return (
                imaginary.exp() * (x - imaginary).ei() - (-imaginary).exp() * (x + imaginary).ei()
            ) / (2 * imaginary)

        return (primitive(acb(1)) - primitive(acb(0))).real
    if name == "equal_carriers":
        return (8 * pi).sqrt()
    if name == "constant_power":
        return arb(2) ** (arb(3) / 4) * (1 - (arb(1) / 2) ** (arb(3) / 2)) * 2 / 3
    low, high = (pi / 84).sqrt(), (pi / 116).sqrt()
    return {
        "sin_sin": (low - high) / 2,
        "cos_cos": (low + high) / 2,
        "sin_cos": (high - low) / 2,
        "cos_sin": (high + low) / 2,
    }[name]


def check(result, expected, bits):
    lower, upper = Fraction(result["lower"]), Fraction(result["upper"])
    rl, rh = rational(expected.lower()), rational(expected.upper())
    assert result["guarantee"] == "enclosure" and result["accuracy_goal"] == "both"
    assert lower <= rl <= rh <= upper, (result, str(expected))
    assert lower == upper == 0 if expected == 0 else not lower <= 0 <= upper
    assert upper - lower <= min(Fraction(1), abs(lower), abs(upper)) / 2**bits
    return str(rl), str(rh)


def public_cases(corpus):
    cases = [dict(case, suite="quadpack") for case in corpus["cases"]]
    for first in ("sin", "cos"):
        for second in ("sin", "cos"):
            cases.append(
                dict(
                    id=first + "_" + second,
                    suite="regression",
                    arguments=["integrate", f"{first}(8*x)*{second}(50*x)/sqrt(x)", "0", "inf"],
                )
            )
    cases.extend(
        [
            dict(
                id="equal_carriers",
                suite="regression",
                arguments=["integrate", "sin(8*x)*sin(8*x)/(x*sqrt(x))", "0", "inf"],
            ),
            dict(
                id="constant_power",
                suite="regression",
                arguments=["integrate", "2^0.75*sqrt(x)", "0.5", "1"],
            ),
        ]
    )
    for index, (p, q, r, s, degree, frequency) in enumerate(WEIGHTS):
        regular = f"x^{degree}"
        if str(frequency).endswith("i"):
            regular += f"*sin({str(frequency)[:-1]}*x)"
        elif frequency:
            regular += f"*exp({frequency}*x)"
        cases.append(
            dict(
                id=f"weight_{index}",
                suite="rational_weights",
                arguments=["integrate-weighted", regular, *map(str, (p, q, r, s))],
            )
        )
        cases.append(
            dict(
                id=f"automatic_weight_{index}",
                suite="automatic_weights",
                arguments=["integrate", f"({regular})*x^({p}/{q})*(1-x)^({r}/{s})", "0", "1"],
            )
        )
    for name, expression, a, b in (
        ("odd_polynomial_phase", "sin(x^3)/(1+x*x)", "-2", "2"),
        ("odd_hyperbolic", "sinh(x)/(1+x*x)", "-1", "1"),
        ("odd_gaussian_tail", "x*exp(-x*x)", "-inf", "inf"),
        ("even_reversed", "cos(x)", "1", "-1"),
    ):
        cases.append(dict(id=name, suite="parity", arguments=["integrate", expression, a, b]))
    return cases


def main():
    from flint import ctx

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--split-exe", type=Path, required=True)
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--runner-arg", action="append", default=[])
    parser.add_argument("--bits", default="128,512")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Recheck and retain results from identical target bytes and inputs",
    )
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("--workers must be positive")
    cases = public_cases(json.loads(CORPUS.read_text()))
    digest = lambda path: hashlib.sha256(path.read_bytes()).hexdigest()
    sources = [
        p
        for base in ("src", "include")
        for p in sorted((ROOT / base).rglob("*"))
        if p.suffix in (".c", ".h")
    ]
    sources += [
        ROOT / n
        for n in (
            "CMakeLists.txt",
            "examples/split_integral.c",
            "examples/calculus_command.c",
            "tools/test_public_modes.py",
            "data/quadpack.json",
        )
    ]
    report = dict(
        passed=False,
        corpus_sha256=digest(CORPUS),
        executable_sha256=digest(args.exe),
        split_executable_sha256=digest(args.split_exe),
        runner_sha256=digest(args.runner) if args.runner else None,
        sources={p.relative_to(ROOT).as_posix(): digest(p) for p in sources},
        results=[],
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    prefix = [str(args.runner.resolve())] if args.runner else []
    previous = json.loads(args.output.read_text()) if args.resume and args.output.exists() else {}
    if previous:
        for key in (
            "corpus_sha256",
            "executable_sha256",
            "split_executable_sha256",
            "runner_sha256",
        ):
            if previous[key] != report[key]:
                raise ValueError("Cannot resume changed target or corpus: " + key)
        for name, expected in previous["sources"].items():
            # This validator rechecks every retained output with its current
            # oracle. Numerical sources and the input corpus must be identical.
            if name != "tools/test_public_modes.py" and report["sources"].get(name) != expected:
                raise ValueError("Cannot resume changed numerical source: " + name)
    retained = {(r["bits"], r["case"]): r for r in previous.get("results", [])}
    positions = {case["id"]: i for i, case in enumerate(cases)}

    def execute(job):
        case, bits, command = job
        prior = retained.get((bits, case["id"]))
        if prior:
            if prior["command"] != command:
                raise ValueError("Cannot resume changed command")
            return prior
        started = time.monotonic()
        process = subprocess.run(command, capture_output=True, text=True, timeout=args.timeout)
        if process.returncode:
            raise RuntimeError((case["id"], bits, process.stdout, process.stderr))
        return dict(
            case=case["id"],
            suite=case["suite"],
            bits=bits,
            command=command,
            stdout=process.stdout,
            stderr=process.stderr,
            seconds=time.monotonic() - started,
        )

    jobs = []
    for bits in map(int, args.bits.split(",")):
        for case in cases:
            if case.get("program"):
                command = prefix + [str(args.split_exe.resolve()), str(bits)]
            else:
                command = prefix + [
                    str(args.exe.resolve()),
                    *case["arguments"],
                    str(bits),
                    "--both",
                ]
            if args.runner:
                command[2:2] = args.runner_arg
            jobs.append((case, bits, command))
    # Only subprocess execution is parallel. FLINT's precision context and all
    # independent reference checks stay in the parent thread.
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        pending = [pool.submit(execute, job) for job in jobs]
        try:
            for future in as_completed(pending):
                row = future.result()
                bits = row["bits"]
                result = json.loads(row["stdout"])
                with ctx.workprec(bits + 512):
                    lower, upper = check(result, reference(row["case"]), bits)
                row.update(result=result, reference_lower=lower, reference_upper=upper)
                if args.runner:
                    counters = re.search(r"XCAL_RV32 exit=0 instructions=(\d+)", row["stderr"])
                    if counters:
                        row["instructions"] = int(counters[1])
                    else:
                        counters = re.search(
                            r"CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)", row["stderr"]
                        )
                        assert counters, row["stderr"]
                        row.update(cycles=int(counters[1]), instructions=int(counters[2]))
                report["results"].append(row)
                report["results"].sort(key=lambda r: (r["bits"], positions[r["case"]]))
                args.output.write_text(json.dumps(report, indent=2) + "\n")
                print("PUBLIC_MODE_PASS", row["case"], bits, round(row["seconds"], 3), flush=True)
        except Exception:
            for future in pending:
                future.cancel()
            raise
    report["passed"] = True
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
