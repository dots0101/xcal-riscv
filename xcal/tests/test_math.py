#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Independent high-precision and exact-rational tests for every xc_math API.

The implementation under test is our built library of included source bodies.
mpmath is only an oracle, never an implementation dependency. Target execution
uses the same case inputs and compares the host and RV32 results bit for bit.
"""
import argparse, ctypes, json, math, os, random, shutil, struct, subprocess
from fractions import Fraction
from pathlib import Path
import mpmath as mp

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261125
mp.mp.dps = 110
rng = random.Random(SEED)
MIN = math.ulp(0.0)
MAX = float.fromhex("0x1.fffffffffffffp1023")


def bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def value(u):
    return struct.unpack("<d", struct.pack("<Q", u))[0]


def ordered(x):
    u = bits(x)
    return ~u & ((1 << 64) - 1) if u >> 63 else u + (1 << 63)


def ulps(a, b):
    if a == b:
        return 0
    if math.isnan(a) or math.isnan(b):
        return 0 if math.isnan(a) and math.isnan(b) else math.inf
    if math.isinf(a) or math.isinf(b):
        return math.inf
    return abs(ordered(a) - ordered(b))


def cast(x):
    if isinstance(x, mp.mpc):
        if x.imag:
            return math.nan
        x = x.real
    try:
        return float(x)
    except OverflowError:
        return math.copysign(math.inf, float(mp.sign(x)))


def real_mp(name, *args):
    if any(math.isnan(x) for x in args):
        return math.nan
    if name in ("sin", "cos", "tan") and not math.isfinite(args[0]):
        return math.nan
    if name in ("exp", "expm1") and args[0] > 1000:
        return math.inf
    if name in ("exp", "expm1") and args[0] < -1000:
        return 0.0 if name == "exp" else -1.0
    if name == "exp2" and args[0] > 2000:
        return math.inf
    if name == "exp2" and args[0] < -2000:
        return 0.0
    if name in ("sinh", "cosh") and abs(args[0]) > 1000:
        return math.copysign(math.inf, args[0]) if name == "sinh" else math.inf
    a = [mp.mpf(x) for x in args]
    try:
        if name == "exp2":
            z = mp.power(2, a[0])
        elif name == "log2":
            z = mp.log(a[0], 2)
        elif name == "log10":
            z = mp.log10(a[0])
        elif name == "cbrt":
            z = mp.sign(a[0]) * mp.root(abs(a[0]), 3)
        elif name == "hypot":
            z = mp.sqrt(a[0] * a[0] + a[1] * a[1])
        elif name == "pow":
            z = mp.power(a[0], a[1])
        else:
            z = getattr(mp, name)(*a)
        return cast(z)
    except (ValueError, ZeroDivisionError):
        return math.nan


def rounded_quotient(x, y):
    q = Fraction(x) / Fraction(y)
    n = q.numerator // q.denominator
    r = q - n
    return n + (r > Fraction(1, 2) or (r == Fraction(1, 2) and n % 2))


def ref(name, args):
    x = args[0]
    if name == "pow":
        y = args[1]
        if y == 0.0 or x == 1.0:
            return 1.0
        if x == -1.0 and math.isinf(y):
            return 1.0
        if math.isnan(x) or math.isnan(y):
            return math.nan
        odd = math.isfinite(y) and y.is_integer() and abs(y) < 2**53 and int(y) & 1
        if x == 0.0:
            return (
                math.copysign(0.0 if y > 0 else math.inf, x)
                if odd
                else (0.0 if y > 0 else math.inf)
            )
        if math.isinf(y):
            return math.inf if (abs(x) > 1) == (y > 0) else 0.0
        if math.isinf(x):
            z = math.inf if y > 0 else 0.0
            return -z if x < 0 and odd else z
        if x < 0 and not y.is_integer():
            return math.nan
    if name in ("floor", "ceil", "trunc", "round"):
        if not math.isfinite(x):
            return x
        if name == "round":
            q = Fraction(abs(x)) + Fraction(1, 2)
            z = float(q.numerator // q.denominator)
            return math.copysign(z, x)
        return (
            math.copysign(0.0, x) if getattr(math, name)(x) == 0 else float(getattr(math, name)(x))
        )
    if name == "fabs":
        return abs(x)
    if name == "copysign":
        return math.copysign(x, args[1])
    if name == "nextafter":
        return math.nextafter(x, args[1])
    if name in ("fmax", "fmin"):
        y = args[1]
        if math.isnan(x):
            return y
        if math.isnan(y):
            return x
        return (max if name == "fmax" else min)(x, y)
    if name == "fdim":
        y = args[1]
        if math.isnan(x) or math.isnan(y):
            return math.nan
        return x - y if x > y else 0.0
    if name in ("fmod", "remainder", "remquo"):
        y = args[1]
        if math.isnan(x) or math.isnan(y) or math.isinf(x) or y == 0:
            return math.nan
        if math.isinf(y):
            return x
        r = Fraction(x) / Fraction(y)
        n = (
            (abs(r.numerator) // r.denominator) * (1 if r >= 0 else -1)
            if name == "fmod"
            else rounded_quotient(x, y)
        )
        z = float(Fraction(x) - n * Fraction(y))
        return math.copysign(0.0, x) if z == 0.0 else z
    if name in ("scalbn", "scalbln", "ldexp"):
        try:
            return math.ldexp(x, args[1])
        except OverflowError:
            return math.copysign(math.inf, x)
    if name == "frexp":
        return math.frexp(x)[0]
    if name == "rootn":
        n = args[1]
        if n == 0:
            return math.nan
        if math.isnan(x):
            return math.nan
        if x < 0 and n % 2 == 0:
            return math.nan
        if x == 0.0:
            z = 0.0 if n > 0 else math.inf
            return math.copysign(z, x) if n % 2 else z
        if math.isinf(x):
            return math.copysign(math.inf if n > 0 else 0.0, x)
        z = mp.power(mp.mpf(abs(x)), mp.mpf(1) / n)
        return math.copysign(cast(z), x)
    if name == "powi":
        return ref("pow", [x, float(args[1])])
    if name == "logbase":
        b = args[1]
        if not b > 0 or b == 1 or not math.isfinite(b):
            return math.nan
        try:
            return cast(mp.log(mp.mpf(x)) / mp.log(mp.mpf(b)))
        except (ZeroDivisionError, ValueError):
            return math.nan
    if name in (
        "sec",
        "csc",
        "cot",
        "asec",
        "acsc",
        "acot",
        "sech",
        "csch",
        "coth",
        "asech",
        "acsch",
        "acoth",
    ):
        if math.isnan(x):
            return math.nan
        z = mp.mpf(x)
        try:
            if name in ("sec", "csc", "cot") and not math.isfinite(x):
                return math.nan
            if name == "acot":
                return cast(mp.atan2(1, z))
            if name in ("asec", "acsc", "acoth") and abs(x) < 1:
                return math.nan
            if name == "asech" and not 0 <= x <= 1:
                return math.nan
            if name == "acsch" and x == 0:
                return math.copysign(math.inf, x)
            if name == "csch" and x == 0:
                return math.copysign(math.inf, x)
            if name == "coth" and x == 0:
                return math.copysign(math.inf, x)
            if name == "csc" and x == 0:
                return math.copysign(math.inf, x)
            if name == "cot" and x == 0:
                return math.copysign(math.inf, x)
            if name == "asec":
                return cast(mp.acos(1 / z))
            if name == "acsc":
                return cast(mp.asin(1 / z))
            if name == "asech":
                return math.inf if x == 0 else cast(mp.acosh(1 / z))
            if name == "acsch":
                return cast(mp.asinh(1 / z))
            if name == "acoth":
                return cast(mp.atanh(1 / z))
            if name == "sech" and abs(x) > 2000:
                return 0.0
            if name == "csch" and abs(x) > 2000:
                return math.copysign(0.0, x)
            return cast(getattr(mp, name)(z))
        except ZeroDivisionError:
            return math.inf
        except ValueError:
            return math.nan
    if name == "hypot" and any(math.isinf(a) for a in args):
        return math.inf
    if name == "atan2":
        y = args[1]
        # Exact signed-zero/infinity convention is tested against the C/Python
        # atan2 contract, since mpmath numbers do not retain negative zero.
        if x == 0 or y == 0 or math.isinf(x) or math.isinf(y):
            return math.atan2(x, y)
    if name == "atanh" and abs(x) == 1:
        return math.copysign(math.inf, x)
    if name == "log1p" and x == -1:
        return -math.inf
    return real_mp(name, *args)


UNARY = "exp exp2 expm1 log log2 log10 log1p sqrt cbrt sin cos tan asin acos atan sinh cosh tanh asinh acosh atanh floor ceil trunc round fabs sec csc cot asec acsc acot sech csch coth asech acsch acoth".split()
BINARY = "pow atan2 hypot copysign fmod remainder nextafter fmax fmin fdim logbase".split()
INTARG = "rootn powi scalbn scalbln ldexp".split()
ALL = UNARY + BINARY + INTARG + ["frexp", "remquo"]


def widepositive():
    return math.ldexp(rng.uniform(0.5, 1.0), rng.randint(-1073, 1024))


def wide():
    return math.copysign(widepositive(), -1 if rng.randrange(2) else 1)


def unary_inputs(name, n):
    xs = [
        0.0,
        -0.0,
        MIN,
        -MIN,
        2 * MIN,
        -2 * MIN,
        2.0**-1022,
        -(2.0**-1022),
        1.0,
        -1.0,
        2.0,
        -2.0,
        MAX,
        -MAX,
        math.inf,
        -math.inf,
        math.nan,
    ]
    xs += [
        math.nextafter(v, d)
        for v in (0.0, -1.0, 1.0, 2.0, math.pi / 2, math.pi, 709.782712893384, -745.1332191019411)
        for d in (-math.inf, math.inf)
    ]
    for _ in range(n):
        if name in ("exp", "expm1", "sinh", "cosh", "sech", "csch"):
            v = rng.uniform(-750, 750)
        elif name == "exp2":
            v = rng.uniform(-1100, 1100)
        elif name in ("log", "log2", "log10", "sqrt"):
            v = widepositive()
        elif name == "log1p":
            v = rng.uniform(-1, 10) if rng.randrange(2) else widepositive()
        elif name in ("asin", "acos", "atanh"):
            v = rng.uniform(-1, 1)
        elif name == "acosh":
            v = 1 + widepositive()
        elif name in ("asec", "acsc", "acoth"):
            v = math.copysign(1 + widepositive(), wide())
        elif name == "asech":
            v = rng.random()
        elif name in ("tanh", "coth"):
            v = rng.uniform(-30, 30)
        else:
            v = wide()
        xs.append(v)
    return xs


def cases(n):
    out = []
    for name in UNARY:
        out += [(name, [x]) for x in unary_inputs(name, n)]
    for name in BINARY:
        special = [
            (0.0, 0.0),
            (-0.0, -0.0),
            (1.0, 1.0),
            (2.0, 3.0),
            (-2.0, 3.0),
            (-2.0, 0.5),
            (math.inf, 1.0),
            (1.0, math.inf),
            (math.nan, 1.0),
            (1.0, math.nan),
            (MAX, MIN),
            (MIN, MAX),
            (math.nan, math.inf),
            (math.inf, math.nan),
        ]
        if name == "pow":
            special += [
                (0.0, -1.0),
                (-0.0, -3.0),
                (-1.0, math.inf),
                (1.0, math.nan),
                (math.nan, 0.0),
            ]
        if name == "logbase":
            special += [(2.0, 0.0), (2.0, 1.0), (2.0, -1.0), (0.0, 2.0)]
        for _ in range(n):
            if name == "pow":
                a, b = widepositive(), rng.uniform(-16, 16)
            elif name == "logbase":
                a, b = widepositive(), widepositive()
            elif name in ("fmod", "remainder"):
                a, b = wide(), wide()
            else:
                a, b = wide(), wide()
            special.append((a, b))
        out += [(name, list(pair)) for pair in special]
    for name in INTARG:
        special = [
            (0.0, 0),
            (0.0, -1),
            (-0.0, -3),
            (1.0, -2147483648),
            (1.0, 2147483647),
            (-8.0, 3),
            (-8.0, -3),
            (-8.0, 2),
            (MAX, 7),
            (MIN, 7),
            (MIN, -7),
            (1e300, 5),
            (1e-300, 5),
            (math.inf, 3),
            (math.nan, 3),
        ]
        for _ in range(n):
            a = widepositive() if name in ("rootn", "powi") else wide()
            b = (
                rng.choice([-2147483648, 2147483647, 2, 3, 5, 7, -5, -7, rng.randint(-1000, 1000)])
                if name == "rootn"
                else rng.randint(-1100, 1100)
            )
            special.append((a, b))
        out += [(name, list(pair)) for pair in special]
    out += [("frexp", [x]) for x in unary_inputs("atan", n)]
    out += [("remquo", [wide(), wide()]) for _ in range(n)]
    return out


def loadlib(path):
    lib = ctypes.CDLL(str(path))
    for name in ALL:
        f = getattr(lib, "xc_" + name)
        f.restype = ctypes.c_double
        if name in UNARY:
            f.argtypes = [ctypes.c_double]
        elif name in BINARY:
            f.argtypes = [ctypes.c_double, ctypes.c_double]
        elif name in INTARG:
            f.argtypes = [ctypes.c_double, ctypes.c_long if name == "scalbln" else ctypes.c_int]
        elif name == "frexp":
            f.argtypes = [ctypes.c_double, ctypes.POINTER(ctypes.c_int)]
        elif name == "remquo":
            f.argtypes = [ctypes.c_double, ctypes.c_double, ctypes.POINTER(ctypes.c_int)]
    return lib


def call(lib, name, args):
    f = getattr(lib, "xc_" + name)
    if name in ("frexp", "remquo"):
        side = ctypes.c_int(0)
        v = f(*args, ctypes.byref(side))
        return v, side.value
    return f(*args), None


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--samples", type=int, default=256)
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--runner", type=Path)
    args = p.parse_args()
    lib = loadlib(args.library.resolve())
    allcases = cases(args.samples)
    stats = {}
    failures = []
    targetcases = []
    for name, a in allcases:
        actual, side = call(lib, name, a)
        expected = ref(name, a)
        error = ulps(actual, expected)
        bound = (
            4
            if name
            in (
                "rootn",
                "logbase",
                "sec",
                "csc",
                "cot",
                "asec",
                "acsc",
                "acot",
                "sech",
                "csch",
                "coth",
                "asech",
                "acsch",
                "acoth",
            )
            else 2
        )
        s = stats.setdefault(name, {"cases": 0, "max_ulp": 0, "limit_ulp": bound, "failures": 0})
        s["cases"] += 1
        if math.isfinite(error):
            s["max_ulp"] = max(s["max_ulp"], error)
        sideok = True
        if name == "frexp" and math.isfinite(a[0]):
            sideok = side == math.frexp(a[0])[1]
        if name == "remquo" and math.isfinite(expected):
            n = rounded_quotient(*a)
            sideok = abs(side) % 8 == abs(n) % 8 and (side == 0 or n == 0 or (side > 0) == (n > 0))
        if error > bound or not sideok:
            s["failures"] += 1
            if len(failures) < 100:
                failures.append(
                    {
                        "function": name,
                        "input": [float(x).hex() if isinstance(x, float) else x for x in a],
                        "actual": actual.hex(),
                        "expected": expected.hex(),
                        "ulp": str(error),
                        "side": side,
                    }
                )
        targetcases.append(
            {
                "function": name,
                "input_bits": [
                    bits(float(a[0])),
                    bits(float(a[1])) if len(a) > 1 and name not in INTARG else 0,
                ],
                "integer_arg": a[1] if name in INTARG else 0,
                "host_bits": bits(actual),
                "side": side,
            }
        )
    # Explicit signed-zero and pole expectations not represented by mpmath.
    signed_tests = [
        ("sin", [-0.0], -0.0),
        ("tan", [-0.0], -0.0),
        ("sqrt", [-0.0], -0.0),
        ("cbrt", [-0.0], -0.0),
        ("expm1", [-0.0], -0.0),
        ("log1p", [-0.0], -0.0),
        ("atan", [-0.0], -0.0),
        ("sinh", [-0.0], -0.0),
        ("tanh", [-0.0], -0.0),
        ("asinh", [-0.0], -0.0),
        ("atanh", [-0.0], -0.0),
        ("csch", [-0.0], -math.inf),
        ("acsch", [-0.0], -math.inf),
    ]
    for name, a, expect in signed_tests:
        actual, _ = call(lib, name, a)
        if bits(actual) != bits(expect):
            failures.append({"function": name, "signed_zero_failure": True})
    out = {
        "seed": SEED,
        "oracle": "mpmath "
        + mp.__version__
        + " at 110 decimal digits + exact Fraction for remainder operations",
        "total_cases": len(allcases) + len(signed_tests),
        "functions": stats,
        "signed_zero_cases": len(signed_tests),
        "failures": failures,
        "passed": not failures,
        "scope": "Deterministic directed and randomized validation; recorded ULP maxima are observed maxima in this corpus.",
    }
    (ROOT / "results").mkdir(exist_ok=True)
    (ROOT / "build/math_accuracy.json").write_text(
        json.dumps(out, indent=2, allow_nan=False) + "\n"
    )
    (ROOT / "build/math_cases.json").write_text(json.dumps(targetcases) + "\n")
    print(
        json.dumps(
            {
                "total_cases": out["total_cases"],
                "functions": len(stats),
                "failures": len(failures),
                "max_observed_ulp": max(s["max_ulp"] for s in stats.values()),
            }
        )
    )
    if failures:
        print(json.dumps(failures[:15], indent=2))
        raise SystemExit(1)
    stability_report(lib)
    if args.runner:
        target_run(targetcases, stats, args.runner.resolve())


def stability_report(lib):
    cases = [
        ("asec", "acos", float.fromhex("0x1.0000000006e26p+0")),
        ("acsc", "asin", float.fromhex("0x1.000003d66a797p+0")),
        ("asech", "acosh", math.nextafter(1.0, 0.0)),
        ("acoth", "atanh", float.fromhex("0x1.000000004efa3p+0")),
    ]
    rows = []
    for f, inner, x in cases:
        expected = cast(getattr(mp, inner)(1 / mp.mpf(x)))
        naive = getattr(lib, "xc_" + inner)(1.0 / x)
        stable = getattr(lib, "xc_" + f)(x)
        rows.append(
            {
                "function": f,
                "input_hex": x.hex(),
                "oracle_hex": expected.hex(),
                "naive_composition_hex": naive.hex(),
                "stable_hex": stable.hex(),
                "naive_ulp_error": ulps(naive, expected),
                "stable_ulp_error": ulps(stable, expected),
            }
        )
    report = {
        "oracle": "110-digit mpmath, exact binary64 input",
        "reason": "Avoid amplification of reciprocal rounding near x=1 using stable factored/log1p identities.",
        "cases": rows,
    }
    (ROOT / "build/math_stability.json").write_text(json.dumps(report, indent=2) + "\n")


def target_run(cases, stats, runner):
    """Execute the same fixed corpus on the official RV32IM runner."""
    work = ROOT / "build/math-target-test"
    work.mkdir(exist_ok=True)
    funcs = ALL
    rows = []
    for c in cases:
        rows.append(
            "{%du,UINT64_C(%d),UINT64_C(%d),%d},"
            % (funcs.index(c["function"]), *c["input_bits"], c["integer_arg"])
        )
    switches = []
    for i, name in enumerate(funcs):
        if name in UNARY:
            expr = f"xc_{name}(a)"
        elif name in BINARY:
            expr = f"xc_{name}(a,b)"
        elif name in INTARG:
            expr = f"xc_{name}(a,cases[i].n)"
        elif name == "frexp":
            expr = "xc_frexp(a,&side)"
        else:
            expr = "xc_remquo(a,b,&side)"
        switches.append(f"case {i}: result={expr}; break;")
    code = (
        """/* Generated deterministic input corpus. SPDX-License-Identifier: MIT */
#include <stdint.h>
#include "xc_math.h"
typedef struct { uint32_t fn; uint64_t a,b; int32_t n; } C;
static const C cases[]={
"""
        + "\n".join(rows)
        + """\n};
static inline double d(uint64_t x){union{uint64_t u;double d;}v={.u=x};return v.d;}
static inline uint64_t u(double x){union{uint64_t u;double d;}v={.d=x};return v.u;}
static void out(const void *p,unsigned n){
 register unsigned a0 __asm__("a0")=1;
 register const void *a1 __asm__("a1")=p;
 register unsigned a2 __asm__("a2")=n;
 register unsigned a7 __asm__("a7")=64;
 __asm__ volatile("ecall":"+r"(a0):"r"(a1),"r"(a2),"r"(a7):"memory");
}
int main(void){
 for(unsigned i=0;i<sizeof(cases)/sizeof(cases[0]);i++){
  double a=d(cases[i].a),b=d(cases[i].b),result=0.; int side=0;
  switch(cases[i].fn){
"""
        + "\n".join(switches)
        + """\n  }
  uint32_t words[3]={(uint32_t)u(result),(uint32_t)(u(result)>>32),(uint32_t)side};out(words,sizeof(words));
 }
 register unsigned a0 __asm__("a0")=0;
 register unsigned a7 __asm__("a7")=93;
 __asm__ volatile("ecall"::"r"(a0),"r"(a7):"memory");
 __builtin_unreachable();
}
"""
    )
    (work / "cases.c").write_text(code)
    cc = os.environ.get("RISCV_CC", "riscv-none-elf-gcc")
    cmd = [
        cc,
        "-march=rv32im",
        "-mabi=ilp32",
        "-O3",
        "-ffp-contract=off",
        "-nostartfiles",
        "-Wl,--gc-sections",
        "-T" + str(ROOT / "integrations/rv32emu/linker.ld"),
        "-I" + str(ROOT / "include"),
        str(ROOT / "integrations/rv32emu/start.S"),
        str(ROOT / "integrations/rv32emu/syscalls.c"),
        str(work / "cases.c"),
        str(ROOT / "build/library-rv32im-software/libxcal.a"),
        "-lm",
        "-o",
        str(work / "math_rv32.elf"),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    p = subprocess.run(
        [str(runner), str(work / "math_rv32.elf")],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=300,
    )
    raw = p.stdout
    if len(raw) != 12 * len(cases):
        raise RuntimeError(f"target payload {len(raw)} != {12*len(cases)}")
    mismatches = []
    by_fn = {}
    for i, c in enumerate(cases):
        lo, hi, side = struct.unpack_from("<IIi", raw, i * 12)
        actual = (hi << 32) | lo
        same = actual == c["host_bits"] or (
            math.isnan(value(actual)) and math.isnan(value(c["host_bits"]))
        )
        # Upstream does not define the exponent out-parameter on NaN/Inf.
        sideok = (
            c["side"] is None or side == c["side"] or not math.isfinite(value(c["input_bits"][0]))
        )
        if not same or not sideok:
            mismatches.append(
                {
                    "case": i,
                    "function": c["function"],
                    "target": hex(actual),
                    "host": hex(c["host_bits"]),
                    "side": side,
                    "host_side": c["side"],
                }
            )
        by_fn[c["function"]] = by_fn.get(c["function"], 0) + 1
    result = {
        "isa": "RV32IM, ILP32, shared libxcal.a and target newlib",
        "cases": len(cases),
        "functions": len(by_fn),
        "mismatches": mismatches[:100],
        "passed": not mismatches,
        "runner": str(runner),
        "elf": str((work / "math_rv32.elf").relative_to(ROOT)),
        "build_command": cmd,
        "comparison": "Bit-for-bit against the independently high-precision-validated host build; NaN payloads ignored.",
    }
    (ROOT / "build/math_rv32.json").write_text(json.dumps(result, indent=2) + "\n")
    print(
        json.dumps(
            {
                "rv32_cases": len(cases),
                "rv32_functions": len(by_fn),
                "rv32_mismatches": len(mismatches),
            }
        )
    )
    if mismatches:
        print(json.dumps(mismatches[:10], indent=2))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
