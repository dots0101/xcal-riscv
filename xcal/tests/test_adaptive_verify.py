#!/usr/bin/env python3
"""Independent exact-rational audit of the simpler scalar counter-design."""
import argparse, ctypes as C, hashlib, json, math, os, random, subprocess
from pathlib import Path
from fractions import Fraction as F
from test_verify import Matrix, Certificate, ROOT, value, is_upper

METHODS = {
    "interval": ("tests/competitors/interval_verifier.c", "xc_verify_interval"),
    "gamma": ("tests/competitors/gamma_verifier.c", "xc_verify_gamma"),
    "adaptive": ("src/linalg/xc_verify_adaptive.c", "xc_verify_solution_adaptive"),
    "adaptive_coarse": ("src/linalg/xc_verify_adaptive.c", "xc_verify_solution_adaptive"),
}


def run(method):
    source, symbol = METHODS[method]
    build = ROOT / "build/verification" / method
    build.mkdir(parents=True, exist_ok=True)
    target = build / (method + (".dll" if os.name == "nt" else ".so"))
    cmd = [
        os.environ.get("CC", "gcc"),
        "-O3",
        "-std=c11",
        "-shared",
        "-fPIC",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-ffp-contract=off",
        "-fno-fast-math",
        *(["-DXCAL_DISABLE_TIGHTER_BOUND=1"] if method == "adaptive_coarse" else []),
        "-Iinclude",
        "-Isrc/internal",
        source,
        "src/linalg/xc_verify.c",
        "src/reduction/xc_acc.c",
        "-lm",
        "-o",
        str(target),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)
    lib = C.CDLL(str(target))
    f = getattr(lib, symbol)
    f.argtypes = [
        C.POINTER(Matrix),
        C.POINTER(C.c_double),
        C.POINTER(C.c_double),
        C.c_double,
        C.POINTER(Certificate),
        C.POINTER(C.c_uint),
    ]
    rng = random.Random(20261211)
    cases = 0
    fallbacks = 0
    row_count = 0

    def check(n, row, col, val, b, x, threshold=1e-8):
        nonlocal cases, fallbacks, row_count
        rr = (C.c_size_t * len(row))(*row)
        cc = (C.c_size_t * max(1, len(col)))(*col)
        vv = (C.c_double * max(1, len(val)))(*val)
        bb = (C.c_double * n)(*b)
        xx = (C.c_double * n)(*x)
        m = Matrix(n, len(val), rr, cc, vv)
        out = Certificate()
        fallback = C.c_uint()
        assert f(C.byref(m), bb, xx, threshold, C.byref(out), C.byref(fallback)) == 0
        infinity = F(0)
        backward = F(0)
        for i in range(n):
            products = [F(val[k]) * F(x[col[k]]) for k in range(row[i], row[i + 1])]
            r = F(b[i]) - sum(products, F(0))
            d = abs(F(b[i])) + sum(map(abs, products), F(0))
            infinity = max(infinity, abs(r))
            backward = max(backward, abs(r) / d if d else F(0))
            row_count += 1
        assert is_upper(out.residual_inf_upper, infinity)
        assert is_upper(out.componentwise_backward_error_upper, backward)
        assert fallback.value or out.componentwise_backward_error_upper <= threshold
        cases += 1
        fallbacks += fallback.value
        return out, fallback.value

    out, fallback = check(1, [0, 1], [0], [1 + 2**-52], [1], [1 - 2**-52], 1e-33)
    assert fallback and out.componentwise_backward_error_upper > 1e-33
    near, near_fallback = check(1, [0, 1], [0], [1], [1 + 1.5e-8], [1], 1e-8)
    if method == "adaptive":
        assert not near_fallback and near.componentwise_backward_error_upper <= 1e-8
    zero, zero_fallback = check(1, [0, 0], [], [], [0], [0])
    if method == "adaptive":
        assert (
            zero.residual_inf_upper == 0
            and zero.componentwise_backward_error_upper == 0
            and not zero_fallback
        )
    tiny, tiny_fallback = check(1, [0, 1], [0], [value(1)], [0], [0.5])
    assert tiny_fallback and tiny.componentwise_backward_error_upper >= 1
    for exponent in (1, 2, 3, 2044, 2045, 2046):
        for mantissa in (0, 1, (1 << 52) - 1):
            v = value((exponent << 52) | mantissa)
            check(1, [0, 1], [0], [v], [v], [1])
    check(1, [0, 3], [0, 0, 0], [1e308, 1, -1e308], [0], [1e308])
    for trial in range(1200):
        n = rng.randrange(1, 10)
        row = [0]
        col = []
        val = []

        def random_value():
            return (
                rng.uniform(-10, 10)
                if trial % 3
                else value(rng.getrandbits(64) & ~(0x7FF << 52) | rng.randrange(2047) << 52)
            )

        x = [random_value() for _ in range(n)]
        b = []
        for i in range(n):
            for k in range(rng.randrange(15)):
                col.append(rng.randrange(n))
                val.append(random_value())
            row.append(len(col))
            exact = sum((F(val[k]) * F(x[col[k]]) for k in range(row[i], row[i + 1])), F(0))
            try:
                b.append(float(exact))
            except OverflowError:
                b.append(0.0)
        if not all(map(math.isfinite, b)):
            b = [0.0] * n
        if trial % 4 == 0:
            b = [random_value() for _ in range(n)]
        check(n, row, col, val, b, x, 1e-8 if trial % 5 else 1e-30)
    # Rejection is part of the public contract, including non-finite thresholds.
    rr = (C.c_size_t * 2)(0, 1)
    cc = (C.c_size_t * 1)(0)
    vv = (C.c_double * 1)(1)
    bb = (C.c_double * 1)(1)
    xx = (C.c_double * 1)(1)
    m = Matrix(1, 1, rr, cc, vv)
    cert = Certificate()
    used = C.c_uint()
    invalid = 0

    def reject(matrix=C.byref(m), threshold=1e-8, out=C.byref(cert), flag=C.byref(used)):
        nonlocal invalid
        assert f(matrix, bb, xx, threshold, out, flag) == 2
        invalid += 1

    for arr in (bb, xx, vv):
        for bad in (math.inf, -math.inf, math.nan):
            arr[0] = bad
            reject()
        arr[0] = 1
    for threshold in (0, -1, math.inf, math.nan):
        reject(threshold=threshold)
    reject(matrix=None)
    reject(out=None)
    reject(flag=None)
    cc[0] = 1
    reject()
    cc[0] = 0
    rr[0] = 1
    reject()
    rr[0] = 0
    sources = [
        source,
        "src/linalg/xc_verify.c",
        "src/reduction/xc_acc.c",
        "include/xc_verify.h",
        "tests/test_adaptive_verify.py",
        "tests/test_verify.py",
    ]
    if method.startswith("adaptive"):
        sources += ["include/xc_verify_adaptive.h"]
    result = {
        "passed": True,
        "method": method,
        "invalid_cases": invalid,
        "command": cmd,
        "sources": {p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in sources},
        "library_sha256": hashlib.sha256(target.read_bytes()).hexdigest(),
        "cases": cases,
        "rows": row_count,
        "exact_fallback_cases": fallbacks,
        "false_zero_tight_threshold_rejected": True,
        "oracle": "Independent Fraction on every binary64 input",
    }
    outdir = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    outdir.mkdir(parents=True, exist_ok=True)
    (outdir / (method + "_validation.json")).write_text(json.dumps(result, indent=2) + "\n")
    print(result)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--method", choices=METHODS)
    a = p.parse_args()
    for method in [a.method] if a.method else METHODS:
        run(method)


if __name__ == "__main__":
    main()
