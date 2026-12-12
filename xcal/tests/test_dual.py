#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
import argparse, os, ctypes as c, json, math, random, subprocess
from pathlib import Path
import mpmath as mp

R = Path(__file__).resolve().parents[1]


class D(c.Structure):
    _fields_ = [("v", c.c_double), ("d", c.c_double), ("active", c.c_uint)]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--library", type=Path, default=R / "build/library-host/libxcal.a")
    args = parser.parse_args()
    target = R / "build" / ("dual_probe.dll" if os.name == "nt" else "dual_probe.so")
    subprocess.run(
        [
            os.environ.get("CC", "cc"),
            "-O2",
            "-shared",
            "-fPIC",
            "-Iinclude",
            "tests/dual_probe.c",
            str(args.library.resolve()),
            "-lm",
            "-o",
            str(target),
        ],
        cwd=R,
        check=True,
    )
    f = c.CDLL(str(target)).dual_probe
    f.argtypes = [c.c_uint, c.c_double]
    f.restype = D
    mp.mp.dps = 90
    rng = random.Random(718)
    count = 0
    maxrel = 0
    functions = [
        mp.exp,
        mp.log,
        mp.sin,
        mp.cos,
        mp.tan,
        mp.asin,
        mp.acos,
        mp.atan,
        mp.sinh,
        mp.cosh,
        mp.tanh,
        mp.asinh,
        mp.acosh,
        mp.atanh,
        mp.sqrt,
        lambda x: mp.sign(x) * mp.root(abs(x), 3),
        mp.log1p,
        mp.expm1,
        mp.sec,
        mp.csc,
        mp.cot,
        lambda x: mp.acos(1 / x),
        lambda x: mp.asin(1 / x),
        lambda x: mp.atan2(1, x),
        mp.sech,
        mp.csch,
        mp.coth,
        lambda x: mp.acosh(1 / x),
        lambda x: mp.asinh(1 / x),
        lambda x: mp.atanh(1 / x),
    ]
    for op, fn in enumerate(functions):
        for j in range(100):
            if op in (5, 6, 13):
                x = rng.uniform(-0.95, 0.95)
            elif op in (1, 14, 16, 27):
                x = rng.uniform(0.01, 0.95)
            elif op in (12, 21, 22, 29):
                x = rng.uniform(1.01, 20)
            elif op in (4, 18, 19, 20):
                x = rng.uniform(0.1, 1.3)
            elif op in (15, 25, 26, 28):
                x = rng.uniform(0.1, 15) * (1 if j % 2 else -1)
            else:
                x = rng.uniform(-10, 10)
            d = f(op, x)
            expected = mp.diff(fn, mp.mpf(x))
            err = float(abs(mp.mpf(d.d) - expected) / max(mp.mpf(1), abs(expected)))
            assert math.isfinite(d.d) and err < 2e-12, (op, x, d.d, str(expected), err)
            maxrel = max(maxrel, err)
            count += 1
    # A zero first tangent must not fabricate a derivative at an active singularity.
    assert math.isnan(f(30, 0).d), "sqrt(x*x) is nondifferentiable at zero"
    assert math.isnan(f(33, 0).d), "negative base with varying real exponent is not locally real"
    assert f(31, 0).d == 0 and f(32, -8).d > 0
    result = {
        "checks": count + 4,
        "max_scaled_error": maxrel,
        "singular_active_derivatives_rejected": True,
        "all_passed": True,
    }
    (R / "build/automatic_differentiation.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
