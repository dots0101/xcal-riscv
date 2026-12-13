#!/usr/bin/env python3
"""Burkardt TEST_INT: all 57 mathematical problems at the published defaults.

The target evaluates every integral and outward sum. FLINT is used only for
independent references. Supplied breakpoints and changes of variables are
recorded explicitly; no target expression contains a reference answer.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
from pathlib import Path
import re
import subprocess
import time

from test_public_modes import check

ROOT = Path(__file__).resolve().parents[1]
SOURCE = "https://people.sc.fsu.edu/~jburkardt/c_src/test_int/test_int.c"


def target_exit(returncode, stderr, runner):
    if not runner:
        return returncode
    match = re.search(r"(?:CORE_RESULT|XCAL_RV32) exit=(\d+)", stderr)
    if not match:
        raise ValueError("Runner did not report the target exit status: " + stderr)
    return int(match[1])


def cases():
    rows = {}

    def add(n, expression, a="0", b="1", **extra):
        rows[n] = dict(id=n, arguments=["integrate", expression, a, b], **extra)

    def pieces(n, *parts, **extra):
        rows[n] = dict(id=n, pieces=[list(p) for p in parts], **extra)

    add(1, "exp(x)")
    pieces(2, ("0", "0", "0.3"), ("1", "0.3", "1"), normalization="Supplied step at 0.3.")
    add(3, "sqrt(x)")
    add(4, "0.92*cosh(x)-cos(x)", "-1", "1")
    add(5, "1/(x^4+x*x+0.9)", "-1", "1")
    pieces(
        6,
        ("sqrt(x)", "0", "0.5"),
        ("sqrt(x)", "0", "1.5"),
        normalization="Split |x+1/2| at -1/2 and translate each half.",
    )
    add(7, "1/sqrt(x)")
    add(8, "1/(1+x^4)")
    add(9, "2/(2+sin(10*pi*x))")
    add(10, "1/(1+x)")
    add(11, "1/(1+exp(x))")
    add(12, "1/exprel(x)", normalization="Continuous removable extension at zero.")
    add(13, "sinc(x)", "0", "10")
    add(
        14,
        "sqrt(50)*exp(-50*pi*x*x)",
        "0",
        "10",
        correction="Untruncated mathematical Gaussian, rather than the C implementation's 1e-10 cutoff.",
    )
    add(15, "25*exp(-25*x)", "0", "10")
    add(16, "50/(pi*(2500*x*x+1))")
    add(17, "sin(50*pi*x)^2")
    add(18, "x/(exp(x)+1)")
    add(19, "log(x)")
    add(20, "1/(x*x+1.005)", "-1", "1")
    add(21, "sech(10*(x-0.2))^2+sech(100*(x-0.4))^4+sech(1000*(x-0.6))^6")
    add(22, "1/(x^4+x*x+1)")
    add(23, "sin(1/x)/x")
    add(24, "+".join(f"cos({7**j}*pi*x)/({2**j}*pi)" for j in range(1, 41)), "0", "0.5")
    pieces(
        25,
        ("log(x)", "0", "0.3"),
        ("log(x)", "0", "0.7"),
        normalization="Split log|x-0.7| at 0.7 and translate each half.",
    )
    pieces(26, ("exp(cos(x))", "0", "2*pi"))
    add(
        27,
        "6*x^3/(1+x)",
        normalization="x=t^6 removes both sqrt(x) and cbrt(x), including the Jacobian.",
    )
    pieces(28, ("exp(-x)*sin(50*x)", "0", "2*pi"))
    pieces(
        29,
        ("1/(x+2)", "0", "e-2"),
        normalization="Supplied step at e-2; the remaining piece is zero.",
    )
    add(30, "cos(x)+5*cos(1.6*x)-2*cos(2*x)+5*cos(4.5*x)+7*cos(9*x)", "2", "7")
    add(31, "1/(1+x*x)", "-4", "4")
    pieces(32, ("exp(x)*cos(x)", "0", "pi"))
    add(
        33,
        "sqrt(x)*exp(-x)",
        "0",
        "inf",
        normalization="x=exp(-t) converts sqrt(-log x) to a Gamma-type tail.",
    )
    add(34, "(10*x-1)*(10*x-1.1)*(10*x-1.2)*(10*x-1.3)")
    pieces(35, ("1/sqrt(x)", "0", "9"), ("1/sqrt(x)", "0", "100"))
    add(36, "-x^(-0.9)*log(x)")
    add(37, "4^(-5)/((x-pi/4)^2+16^(-5))")
    pieces(38, ("cos(8*sin(x))", "0", "pi"))
    pieces(39, ("x^(-0.5)", "0", "1/3"), ("x^(-0.5)", "0", "2/3"))
    pieces(40, ("x^(-0.5)", "0", "pi/4"), ("x^(-0.5)", "0", "1-pi/4"))
    pieces(
        41,
        ("1/(1+2^(-3)+sin(x))", "-pi/2", "pi/2"),
        normalization="x=sin(t) removes the sqrt(1-x^2) endpoint weight.",
    )
    add(
        42,
        "2^0.3*x^(-0.7)*(1+x*x)^(-0.3)",
        normalization="x=2 atan(t): sin(x)=2t/(1+t^2), dx=2/(1+t^2) dt.",
    )
    add(
        43,
        "x^(-0.7)*exp(-x)",
        "0",
        "inf",
        normalization="x=exp(-t) converts log(1/x)^(-0.7) to a Gamma-type tail.",
    )
    add(44, "exp(20*(x-1))*sin(4*x)")
    pieces(
        45,
        ("cos(2*(1-cos(x)))", "0", "pi"),
        normalization="x=(1-cos(t))/2 removes the sqrt(x(1-x)) endpoint weight.",
    )
    pieces(
        46,
        ("1", "0", "2*pi"),
        correction="The published default alpha is zero; its stale stored decimal is not 2*pi.",
    )
    add(47, "sqrt(x)*log(x)")
    add(48, "log(x)/sqrt(x)")
    pieces(
        49,
        ("(1-x)*log(x)/2", "0", "1"),
        ("(1+x)*log(x)/2", "0", "8"),
        ("(2-x)*log(x)/2", "0", "2"),
        ("(2+x)*log(x)/2", "0", "7"),
        normalization="t=x^2, then split log|(t-1)(t-2)| into its two logarithms and translate at 1 and 2.",
    )
    add(50, "log(x)*sin(10*pi*x)")
    add(
        51,
        "-x*exp(-x)/(1+x*x)^2",
        "0",
        "inf",
        normalization="x=exp(-t) removes the logarithmic endpoint.",
        correction="Integration by parts gives (J-1)/2, J=sin(1)Ci(1)+cos(1)(pi/2-Si(1)); the upstream /pi formula is inconsistent with its integrand.",
    )
    rows[52] = dict(
        id=52,
        arguments=["pv", "1/(5*x^3+6)", "-1", "5", "0"],
        normalization="Ordinary improper integral diverges. Test the stated finite answer as a Cauchy principal value and separately reject the ordinary integral.",
    )
    pieces(
        53,
        ("1/(2*sqrt(x)*sqrt(3-x))", "0", "2"),
        ("1/(2*sqrt(x)*sqrt(3+x))", "0", "1"),
        normalization="t=x^2+2x-2, split at t=0, then reflect the negative half.",
    )
    add(54, "2/(2+sin(10*pi*x))")
    add(55, "exp(-9*(x-0.75)^2)")
    add(56, "1/(x^6+0.9)", "-1", "1")
    add(57, "sqrt(x^3)")
    # All eight Bailey and all three Catalan definitions in QUADPACK's
    # pinned module, including i1 and g1/g3 skipped by its current driver.
    add(101, "atan(sqrt(1+x*x))/((1+x*x)*sqrt(1+x*x))")
    add(102, "x*log(1+x)")
    add(103, "x*x*atan(x)")
    pieces(104, ("exp(x)*cos(x)", "0", "pi/2"))
    add(105, "atan(sqrt(2+x*x))/((1+x*x)*sqrt(2+x*x))")
    pieces(
        106,
        ("x*x*log(x)/((x*x-1)*(x^4+1))", "0", "0.5"),
        ("exp(-3*x)/(2*exprel(-2*x)*(1+exp(-4*x)))", "0", "log(2)"),
        normalization="For the upper half x=exp(-t); exprel retains the removable limit at t=0.",
    )
    pieces(107, ("1/sinc(x)^2", "0", "pi/4"))
    pieces(108, ("x*sin(x)/(1+cos(x)^2)", "0", "pi"))
    add(109, "-log(x)/(1+x*x)")
    pieces(110, ("1/(sinc(x)*cos(x))", "0", "pi/4"))
    pieces(111, ("1/(4*sinc(x))", "-pi/2", "pi/2"))
    add(201, "x^(-0.9)*log(x)^2")
    add(202, "(1-x)^(-0.9)*log(1-x)")
    add(203, "log(x)/sqrt(x*(1-x))")
    add(204, "(log(x)+log(1-x))/sqrt(x*(1-x))")
    add(205, "x^(-2/3)*log(x)^3")
    add(301, "sin(3*x^5)/x", "0", "inf")
    add(302, "sin(-7*x^4)/x^3", "0", "inf")
    add(303, "x^2*cos(5*x^6)", "0", "inf")
    add(304, "sin(3*x)*sin(7*x)/x", "0", "inf")
    add(305, "sin(3*x)^2/(x*sqrt(x))", "0", "inf")
    add(306, "sinc(-3*x)", "0", "inf")
    add(401, "x^(-2/3)/(x+2)", "0", "inf")
    add(402, "-2*log(x)/(sqrt(x)*(x+3))", "0", "inf")
    add(403, "1/((x+1)*(x+2))", "0", "inf")
    add(404, "log(x)/((x+2)*(x+5))", "0", "inf")
    add(405, "sqrt(x)/((2*x+1)*(3*x+4))", "0", "inf")
    add(406, "-7*sqrt(x)*log(x)/(3*(2*x+1)*(3*x+4))", "0", "inf")
    add(407, "x^(3/2)/((x+1)*(x+3)*(x+7))", "inf", "0")
    add(408, "x*log(x)/((x+2)*(x+3)*(x+5))", "0", "inf")
    add(501, "x^(-2/3)*log(x)^2*exp(2*x)*cos(3*x+1/7)")
    add(502, "-3*sqrt(x)*log(x)^3*sin(-2*x+1/5)/exp(x/2+1/3)", "0", "2")
    add(503, "log(x)*exp(-x/3)", "0", "1.5")
    add(504, "x^(1/3)*log(x)*log(x)*exp(2*x)*exp(-3*x)*sin(x)", "0", "0.5")
    add(505, "log(x)*exp(x)*cos(x)", "2", "0")
    add(506, "x^(-3/4)*log(x)^4", "0", "3")
    add(507, "log(x)^2*exp(1-x)*cos(0*x+pi/3)", "0", "2")
    add(508, "log(x)*exp(-x)*sin(7*x-2/3)", "0", "0.625")
    add(509, "sqrt(x)*exp(-x)*cos(2*x+1/3)", "0", "2")
    add(510, "x^(-1/3)*sin(3*x-1/2)", "0", "1.5")
    for n, row in rows.items():
        row["suite"] = (
            "test_int"
            if n < 100
            else (
                "quadpack_extra"
                if n < 200
                else (
                    "logarithmic_weights"
                    if n < 300
                    else (
                        "oscillatory_moments"
                        if n < 400
                        else "rational_mellin" if n < 500 else "logarithmic_carriers"
                    )
                )
            )
        )
    return list(rows.values())


def reference(n):
    from flint import acb, arb

    pi, e = arb.pi(), arb(1).exp()
    if n == 1:
        return e - 1
    if n == 2:
        return arb(7) / 10
    if n == 3:
        return arb(2) / 3
    if n == 4:
        return arb("1.84") * arb(1).sinh() - 2 * arb(1).sin()
    if n in (5, 56):
        # Independent complex-ball quadrature on a nonsingular interval.
        return acb.integral(
            lambda x, analytic: (
                1 / (x**4 + x * x + arb("0.9")) if n == 5 else 1 / (x**6 + arb("0.9"))
            ),
            -1,
            1,
        ).real
    if n == 6:
        return (arb("0.5") ** arb("1.5") + arb("1.5") ** arb("1.5")) * 2 / 3
    if n == 7:
        return arb(2)
    if n == 8:
        return pi / (4 * arb(2).sqrt()) + (1 + arb(2).sqrt()).log() / (2 * arb(2).sqrt())
    if n in (9, 54):
        return 2 / arb(3).sqrt()
    if n == 10:
        return arb(2).log()
    if n == 11:
        return 1 + arb(2).log() - (1 + e).log()
    if n == 12:
        return pi * pi / 6 + (1 - 1 / e).log() - (1 / e).polylog(2)
    if n == 13:
        return arb(10).si()
    if n == 14:
        return (10 * (50 * pi).sqrt()).erf() / 2
    if n == 15:
        return 1 - arb(-250).exp()
    if n == 16:
        return arb(50).atan() / pi
    if n == 17:
        return arb(1) / 2
    if n == 18:
        return pi * pi / 12 + (-1 / e).polylog(2) - (1 + 1 / e).log()
    if n == 19:
        return arb(-1)
    if n == 20:
        return 2 * (1 / arb("1.005").sqrt()).atan() / arb("1.005").sqrt()
    if n == 21:

        def primitive(x, power):
            t = x.tanh()
            return t if power == 2 else t - t**3 / 3 if power == 4 else t - 2 * t**3 / 3 + t**5 / 5

        return sum(
            (primitive(arb(k) * (1 - arb(c)), p) - primitive(-arb(k) * arb(c), p)) / k
            for k, c, p in ((10, "0.2", 2), (100, "0.4", 4), (1000, "0.6", 6))
        )
    if n == 22:
        return arb(9).log() / 8 + pi / arb(48).sqrt()
    if n == 23:
        return pi / 2 - arb(1).si()
    if n == 24:
        return -(1 - arb(14) ** (-40)) / (15 * pi * pi)
    if n == 25:
        return arb("0.3") * arb("0.3").log() + arb("0.7") * arb("0.7").log() - 1
    if n == 26:
        return 2 * pi * arb(1).bessel_i(0)
    if n == 27:
        return 5 - 6 * arb(2).log()
    if n == 28:
        return arb(50) / 2501 * (1 - (-2 * pi).exp())
    if n == 29:
        return 1 - arb(2).log()
    if n == 30:
        return sum(
            arb(c) / arb(k) * ((arb(k) * 7).sin() - (arb(k) * 2).sin())
            for c, k in ((1, "1"), (5, "1.6"), (-2, "2"), (5, "4.5"), (7, "9"))
        )
    if n == 31:
        return 2 * arb(4).atan()
    if n == 32:
        return -(pi.exp() + 1) / 2
    if n == 33:
        return pi.sqrt() / 2
    if n == 34:
        return arb(1627879) / 1500
    if n == 35:
        return arb(26)
    if n == 36:
        return arb(100)
    if n == 37:
        return ((4 - pi) * 256).atan() + (pi * 256).atan()
    if n == 38:
        return pi * arb(8).bessel_j(0)
    if n == 39:
        return 2 * ((arb(1) / 3).sqrt() + (arb(2) / 3).sqrt())
    if n == 40:
        return 2 * ((pi / 4).sqrt() + (1 - pi / 4).sqrt())
    if n == 41:
        return pi / (arb("1.125") ** 2 - 1).sqrt()
    if n == 42:
        return arb(2) ** arb("-1.7") * arb("0.15").gamma() ** 2 / arb("0.3").gamma()
    if n == 43:
        return arb("0.3").gamma()
    if n == 44:
        return (20 * arb(4).sin() - 4 * arb(4).cos() + 4 * arb(-20).exp()) / 416
    if n == 45:
        return pi * arb(2).cos() * arb(2).bessel_j(0)
    if n == 46:
        return 2 * pi
    if n == 47:
        return -arb(4) / 9
    if n == 48:
        return arb(-4)
    if n == 49:
        return 61 * arb(2).log() + arb(77) / 4 * arb(7).log() - 27
    if n == 50:
        return (-arb.const_euler() - (10 * pi).log() + (10 * pi).ci()) / (10 * pi)
    if n == 51:
        return (arb(1).ci() * arb(1).sin() + (pi / 2 - arb(1).si()) * arb(1).cos() - 1) / 2
    if n == 52:
        return (arb(125) / 631).log() / 18
    if n == 53:
        return pi / 2 - (1 / arb(2).sqrt()).atan() + arb(3).log() / 2
    if n == 55:
        return pi.sqrt() * (arb("0.75").erf() + arb("2.25").erf()) / 6
    if n == 57:
        return arb(2) / 5
    if n == 101:
        return pi / 4 - pi * arb(2).sqrt() / 2 + 3 * arb(2).sqrt() * arb(2).sqrt().atan() / 2
    if n == 102:
        return arb(1) / 4
    if n == 103:
        return (pi - 2 + 2 * arb(2).log()) / 12
    if n == 104:
        return ((pi / 2).exp() - 1) / 2
    if n == 105:
        return 5 * pi * pi / 96
    if n == 106:
        return pi * pi * (2 - arb(2).sqrt()) / 32
    if n == 107:
        return -pi * pi / 16 + pi * arb(2).log() / 4 + arb.const_catalan()
    if n == 108:
        return pi * pi / 4
    if n in (109, 110, 111):
        return arb.const_catalan()
    if n == 201:
        return arb(2000)
    if n == 202:
        return arb(-100)
    if n == 203:
        return -2 * pi * arb(2).log()
    if n == 204:
        return -4 * pi * arb(2).log()
    if n == 205:
        return arb(-486)
    if n == 301:
        return pi / 10
    if n == 302:
        return -(14 * pi).sqrt() / 4
    if n == 303:
        return (pi / 10).sqrt() / 6
    if n == 304:
        return (arb(10) / 4).log() / 2
    if n == 305:
        return (3 * pi).sqrt()
    if n == 306:
        return pi / 6
    if n == 401:
        return 2 * pi / (arb(3).sqrt() * arb(2) ** (arb(2) / 3))
    if n == 402:
        return -2 * pi * arb(3).log() / arb(3).sqrt()
    if n == 403:
        return arb(2).log()
    if n == 404:
        return (arb(5).log() ** 2 - arb(2).log() ** 2) / 6
    if n in (405, 406):
        a, b = arb(1) / 2, arb(4) / 3
        return (
            pi * (b.sqrt() - a.sqrt()) / 5
            if n == 405
            else (-7 * pi * (b.sqrt() * b.log() - a.sqrt() * a.log()) / 15)
        )
    if n == 407:
        return -pi * (arb(1) / 12 - 3 * arb(3).sqrt() / 8 + 7 * arb(7).sqrt() / 24)
    if n == 408:
        return arb(2).log() ** 2 / 3 - 3 * arb(3).log() ** 2 / 4 + 5 * arb(5).log() ** 2 / 12
    if 501 <= n <= 510:
        from math import comb, factorial

        # Independent FLINT generalized hypergeometric evaluation:
        # int_0^1 t^(q-1)*log(t)^j*exp(z*t) dt
        # = (-1)^j*j!/q^(j+1) * (j+1)F(j+1)([q], [q+1], z).
        # This does not use the target's complex coefficient/moment recurrence.
        parameters = (
            (1, arb(-2) / 3, 2, 2, 3, arb(1) / 7, 1, False),
            (-3 * (-arb(1) / 3).exp(), arb(1) / 2, 3, -arb(1) / 2, -2, arb(1) / 5, 2, True),
            (1, 0, 1, -arb(1) / 3, 0, 0, arb(3) / 2, False),
            (1, arb(1) / 3, 2, -1, 1, 0, arb(1) / 2, True),
            (-1, 0, 1, 1, 1, 0, 2, False),
            (1, -arb(3) / 4, 4, 0, 0, 0, 3, False),
            (arb(1).exp() / 2, 0, 2, -1, 0, 0, 2, False),
            (1, 0, 1, -1, 7, -arb(2) / 3, arb(5) / 8, True),
            (1, arb(1) / 2, 0, -1, 2, arb(1) / 3, 2, False),
            (1, -arb(1) / 3, 0, 0, 3, -arb(1) / 2, arb(3) / 2, True),
        )
        amplitude, power, k, rate, frequency, phase, length, sine = parameters[n - 501]
        q, length = arb(power) + 1, arb(length)
        z = acb(rate, frequency) * length
        value = sum(
            comb(k, j)
            * length.log() ** (k - j)
            * (-1) ** j
            * factorial(j)
            / q ** (j + 1)
            * z.hypgeom([q] * (j + 1), [q + 1] * (j + 1))
            for j in range(k + 1)
        )
        value *= amplitude * length**q * acb(0, phase).exp()
        return value.imag if sine else value.real
    raise ValueError(n)


def main():
    from flint import ctx

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--pieces", type=Path, required=True)
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--runner-arg", action="append", default=[])
    parser.add_argument("--bits", default="128")
    parser.add_argument("--select", default="")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--resume", action="store_true", help="Reuse checked results from the same executable bytes"
    )
    args = parser.parse_args()
    selected = {int(x) for x in args.select.split(",") if x}
    report = dict(
        source=SOURCE,
        quadpack_source="https://github.com/jacobwilliams/quadpack/blob/ab42d50794280a8e7996f2ee4cda1f8753dfde5b/test/quadpack_test_module.F90",
        contract="Full width <= 2^-bits both absolutely and relatively.",
        programs={
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (args.exe, args.pieces, *([args.runner] if args.runner else []))
        },
        cases=[],
    )
    previous = json.loads(args.output.read_text()) if args.resume and args.output.exists() else {}
    if previous:
        if previous["programs"] != report["programs"]:
            raise ValueError("Cannot resume results from different executable bytes")
    retained = {(r["bits"], r["id"]): r for r in previous.get("cases", []) if r["passed"]}
    jobs = []
    for bits in map(int, args.bits.split(",")):
        ctx.prec = max(512, bits + 192)
        for case in cases():
            if selected and case["id"] not in selected:
                continue
            expected = reference(case["id"])
            assert expected.is_finite(), (case["id"], expected)
            # FLINT context is process-global: compute references serially.
            jobs.append((bits, case, expected))

    def run(job):
        bits, case, expected = job
        command = [str(args.runner)] if args.runner else []
        if "pieces" in case:
            command += [str(args.pieces), str(bits), *sum(case["pieces"], [])]
        else:
            command += [str(args.exe), *case["arguments"], str(bits), "--both"]
        if args.runner:
            command[2:2] = args.runner_arg
        prior = retained.get((bits, case["id"]))
        if prior:
            assert prior["command"] == command
            assert prior["exit_code"] == 0
            check(prior["result"], expected, bits)
            return prior
        started = time.monotonic()
        row = dict(case, bits=bits, command=command)
        try:
            proc = subprocess.run(command, capture_output=True, text=True, timeout=args.timeout)
            row.update(exit_code=proc.returncode, stderr=proc.stderr)
            if proc.returncode:
                raise ValueError(proc.stderr)
            text = proc.stdout
            start, end = text.find("{"), text.rfind("}") + 1
            value = json.loads(text[start:end])
            row["result"] = value
            row["reference"] = check(value, expected, bits)
            row["passed"] = True
        except (ValueError, AssertionError, subprocess.TimeoutExpired) as error:
            row.update(passed=False, error=str(error))
        row["host_seconds"] = time.monotonic() - started
        print(
            "TEST_INT", case["id"], bits, row["passed"], round(row["host_seconds"], 3), flush=True
        )
        return row

    args.output.parent.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for future in as_completed([pool.submit(run, job) for job in jobs]):
            report["cases"].append(future.result())
            report["cases"].sort(key=lambda r: (r["bits"], r["id"]))
            args.output.write_text(json.dumps(report, indent=2) + "\n")
    if not all(row["passed"] for row in report["cases"]):
        raise SystemExit(1)
    report["negative_controls"] = []
    for expression, a, b in (
        ("1/(x*(5*x^3+6))", "-1", "5"),
        ("log(x)/x", "0", "1"),
        ("log(1-x)/(1-x)", "0", "1"),
        ("cos(x)/x", "0", "inf"),
        ("sin(x)^2/x", "0", "inf"),
        ("cos(x)^2/sqrt(x)", "0", "inf"),
    ):
        command = [str(args.runner)] if args.runner else []
        command += [str(args.exe), "integrate", expression, a, b, "128", "--both"]
        if args.runner:
            command[2:2] = args.runner_arg
        prior = next(
            (r for r in previous.get("negative_controls", []) if r["command"] == command), None
        )
        if prior:
            assert prior["rejected"] and prior["exit_code"] == 4
            assert (
                target_exit(
                    prior.get("host_exit_code", prior["exit_code"]), prior["stderr"], args.runner
                )
                == 4
            )
            assert "Could not certify" in prior["stderr"]
            report["negative_controls"].append(prior)
            continue
        proc = subprocess.run(command, capture_output=True, text=True, timeout=args.timeout)
        status = target_exit(proc.returncode, proc.stderr, args.runner)
        assert proc.returncode != 0 and status == 4 and "Could not certify" in proc.stderr, (
            command,
            proc,
        )
        report["negative_controls"].append(
            dict(
                command=command,
                exit_code=status,
                host_exit_code=proc.returncode,
                stderr=proc.stderr,
                rejected=True,
            )
        )
        args.output.write_text(json.dumps(report, indent=2) + "\n")
    report["passed"] = True
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
