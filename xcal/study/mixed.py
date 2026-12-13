from controls import read_control
from fractions import Fraction as F
from textwrap import indent
from pathlib import Path
import json
import os
import random
import subprocess as sp
import sys

here = Path(__file__).resolve().parent
d = here.parent / "build/candidate/mixed"
expr = [
    "exp(sin(x)+x*x/3)",
    "cos(5*x*x+exp(x))/(2+x*x)",
    "exp(-x*x)*sin(13*x+x*x)",
    "log(2+x+sin(x*x))*exp(-x)",
    "sqrt(1+x*x+sin(x))*cos(x*x)",
    "sin(20*x*x+cos(3*x))",
    "exp(sin(x))/(1+100*(x-0.375)^2)",
    "1/(2+x+sin(4*x))",
]


# Freeze the eight extra cases before timing. Use integer coefficients so
# parsing and binary conversion introduce no extra input uncertainty.
rng = random.Random(20261213)
coeff = [(rng.randrange(3, 15), rng.randrange(2, 10)) for j in range(8)]
for j, (u, v) in enumerate(coeff):
    expr.append(
        [
            f"cos({u}*x+sin({v}*x*x))/(2+x*x)",
            f"exp(sin({u}*x)-x*x/{v})",
            f"log(2+cos({v}*x))/({u}+x*x)",
            f"1/({u}+x*x+sin({v}*x))",
        ][j % 4]
    )


def formula(t, i, analytic=True):
    if i == 0:
        return (t.sin() + t * t / 3).exp()
    if i == 1:
        return (5 * t * t + t.exp()).cos() / (2 + t * t)
    if i == 2:
        return (-t * t).exp() * (13 * t + t * t).sin()
    if i == 3:
        return (2 + t + (t * t).sin()).log(analytic=analytic) * (-t).exp()
    if i == 4:
        return (1 + t * t + t.sin()).sqrt(analytic=analytic) * (t * t).cos()
    if i == 5:
        return (20 * t * t + (3 * t).cos()).sin()
    if i == 6:
        return t.sin().exp() / (1 + 100 * (t - 0.375) ** 2)
    if i == 7:
        return 1 / (2 + t + (4 * t).sin())
    u, v = coeff[i - 8]
    if i % 4 == 0:
        return (u * t + (v * t * t).sin()).cos() / (2 + t * t)
    if i % 4 == 1:
        return ((u * t).sin() - t * t / v).exp()
    if i % 4 == 2:
        return (2 + (v * t).cos()).log(analytic=analytic) / (u + t * t)
    return 1 / (u + t * t + (v * t).sin())


def refs():
    from flint import acb, ctx

    ctx.prec = 720
    ref = {}
    for i in range(len(expr)):
        v = acb.integral(lambda t, a: formula(t, i, a), 0, 1, use_heap=True)
        assert v.imag.contains(0) and v.real.rel_accuracy_bits() > 630
        ref[str(i)] = [str(v.real.lower().fmpq()), str(v.real.upper().fmpq())]
    (d / "references.json").write_text(json.dumps(ref, indent=1))


def valid(val, b, i):
    ref = json.loads((d / "references.json").read_bytes())
    l, h = F(val["lower"]), F(val["upper"])
    a, c = map(F, ref[str(i)])
    return l <= a <= c <= h and (h - l) * (2**b) <= min(abs(l), abs(h))


# Each template receives the same (u, v) as the expression and reference above.
CALLBACKS = (
    """acb_sqr(a, x, p);
acb_mul_ui(b, a, {v}, p);
acb_sin(b, b, p);
acb_add_ui(a, a, 2, p);
acb_addmul_ui(b, x, {u}, p);
acb_cos(b, b, p);
acb_div(y, b, a, p);""",
    """acb_mul_ui(a, x, {u}, p);
acb_sin(a, a, p);
acb_sqr(b, x, p);
acb_div_ui(b, b, {v}, p);
acb_sub(a, a, b, p);
acb_exp(y, a, p);""",
    """acb_mul_ui(a, x, {v}, p);
acb_cos(a, a, p);
acb_add_ui(a, a, 2, p);
acb_log_analytic(a, a, order != 0, p);
acb_sqr(b, x, p);
acb_add_ui(b, b, {u}, p);
acb_div(y, a, b, p);""",
    """acb_mul_ui(a, x, {v}, p);
acb_sin(a, a, p);
acb_add_ui(a, a, {u}, p);
acb_sqr(b, x, p);
acb_add(a, a, b, p);
acb_inv(y, a, p);""",
)


def callbacks():
    header = (here / "opaque.h").read_text().split("#undef START")[0]
    for j, (u, v) in enumerate(coeff):
        body = CALLBACKS[j % len(CALLBACKS)].format(u=u, v=v)
        header += f"START({8 + j})\n{indent(body, '    ')}\nEND\n"
    (d / "public_flint_callbacks.h").write_text(header + "#undef START\n#undef END\n")


def build(prefix):
    from rules import tables
    from area import sha

    d.mkdir(exist_ok=True, parents=True)
    callbacks()
    tables(d)
    header = "static const problem problems[] = {\n"
    for i, e in enumerate(expr):
        header += (
            '    {0,0,1,1,"0",{"'
            + e
            + '"},{"0"},{"1"}\n#ifdef USE_FLINT\n    ,fun'
            + str(i)
            + "\n#endif\n    },\n"
        )
    (d / "public_cases.h").write_text(header + "};\n")
    source = (
        Path("tests/benchmark_public.c")
        .read_text()
        .replace('#include "xc_expression.h"', '#include "xc_expression_internal.h"')
    )
    key = "evaluations += (unsigned long)work.evaluations;"
    assert source.count(key) == 1
    source = source.replace(
        key,
        """if (status || !work.panels || !expression[k]->primitive_attempted || expression[k]->primitive) return 7;
            """
        + key,
    ).replace(
        "fflush(stdout);",
        """fflush(stdout);
#ifdef ROM_RULES
    extern void profile(void);
    profile();
#endif""",
    )
    (d / "client.c").write_text(source)
    cc = os.environ["RISCV_CC"]
    stats = {}
    for mode in ["s", "f", "t", "h", "r", "o"]:
        cpu = "t4" if mode in "hr" else "iss"
        folder = "integrations/" + ("mycpu" if cpu == "t4" else "rv32emu")
        out = d / (mode + ".elf")
        cmd = [
            cc,
            "-O3",
            "-std=c11",
            "-march=rv32im" + ("_zicsr" if cpu == "t4" else ""),
            "-mabi=ilp32",
            "-ffunction-sections",
            "-fdata-sections",
            "-ffp-contract=off",
            "-fno-fast-math",
            "-DXCAL_TRACK_HEAP",
            "-nostartfiles",
            "-Wl,--gc-sections",
            "-T" + folder + "/linker.ld",
            "-I" + str(d),
            d / "client.c",
            folder + "/start.S",
            "integrations/rv32emu/syscalls.c",
        ]
        if mode in "ft":
            if mode == "t":
                cmd += [
                    "-DROM_RULES",
                    "-Wl,--wrap=arb_hypgeom_legendre_p_ui_root",
                    here / "nodes.c",
                ]
            cmd += [
                "-DUSE_FLINT",
                "-I" + str(prefix / "include/flint"),
                "-I" + str(prefix / "include"),
                "tests/flint_unused_lll.c",
                *[prefix / "lib" / n for n in ("libflint.a", "libmpfr.a", "libgmp.a")],
            ]
        else:
            lib = (
                d.parent
                / {"s": "iss", "h": "custom1", "r": "software", "o": "mixed"}[mode]
                / "libxcal.a"
            )
            if mode == "o":
                lib.write_bytes(read_control("rv32im.a"))
            cmd += ["-Iinclude", "-Isrc/internal", "-Ivendor/libbf-2025-06-03", lib]
        sp.run(cmd + ["-lm", "-o", out], check=True)
        sz = (
            sp.check_output(
                [Path(cc).with_name(Path(cc).name.replace("gcc", "size")), out],
                text=True,
            )
            .splitlines()[-1]
            .split()[:3]
        )
        stats[mode] = dict(sha=sha(out), size=list(map(int, sz)))
    (d / "build.json").write_text(
        json.dumps(
            dict(
                expr=expr,
                stats=stats,
                libs={
                    n: sha(prefix / "lib" / n)
                    for n in ("libflint.a", "libmpfr.a", "libgmp.a")
                },
            ),
            indent=1,
        )
    )


if __name__ == "__main__":
    build(Path(sys.argv[1]).resolve())
    refs()
    print("PREPARED", len(expr))
