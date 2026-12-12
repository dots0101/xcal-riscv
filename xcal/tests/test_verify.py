#!/usr/bin/env python3
"""Independent rational checks for residuals and outward error certificates."""
import ctypes as C
from fractions import Fraction as F
import hashlib
import json
import math
import os
from pathlib import Path
import random
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


class Matrix(C.Structure):
    _fields_ = [
        ("n", C.c_size_t),
        ("nnz", C.c_size_t),
        ("row", C.POINTER(C.c_size_t)),
        ("column", C.POINTER(C.c_size_t)),
        ("value", C.POINTER(C.c_double)),
    ]


class Certificate(C.Structure):
    _fields_ = [
        ("residual_inf_upper", C.c_double),
        ("componentwise_backward_error_upper", C.c_double),
        ("worst_row", C.c_size_t),
    ]


def bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def value(x):
    return struct.unpack("<d", struct.pack("<Q", x))[0]


def round_nearest(x):
    try:
        return float(x)
    except OverflowError:
        return -math.inf if x < 0 else math.inf


def is_upper(bound, exact):
    return bound == math.inf or F(bound) >= exact


def main():
    build = ROOT / "build/verify"
    build.mkdir(parents=True, exist_ok=True)
    libpath = build / ("verify.dll" if os.name == "nt" else "verify.so")
    sources = ["src/linalg/xc_verify.c", "src/reduction/xc_acc.c"]
    cmd = [
        os.environ.get("CC", "gcc"),
        "-std=c11",
        "-O3",
        "-shared",
        "-fPIC",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-ffp-contract=off",
        "-fno-fast-math",
        "-Iinclude",
        "-Isrc/internal",
        *sources,
        "-o",
        str(libpath),
    ]
    subprocess.run(cmd, cwd=ROOT, check=True)
    lib = C.CDLL(str(libpath))
    common = [C.POINTER(Matrix), C.POINTER(C.c_double), C.POINTER(C.c_double)]
    lib.xc_residual_exact.argtypes = common + [C.POINTER(C.c_double)]
    lib.xc_verify_solution.argtypes = common + [C.POINTER(Certificate)]
    rng = random.Random(0xC371F1)
    rows = 0
    cases = 0
    max_excess = F(0)

    def check(n, ptr, col, val, b, x):
        nonlocal rows, cases, max_excess
        pp = (C.c_size_t * len(ptr))(*ptr)
        cc = (C.c_size_t * max(1, len(col)))(*col)
        vv = (C.c_double * max(1, len(val)))(*val)
        bb = (C.c_double * n)(*b)
        xx = (C.c_double * n)(*x)
        a = Matrix(n, len(val), pp, cc, vv)
        r = (C.c_double * n)()
        out = Certificate()
        assert lib.xc_residual_exact(C.byref(a), bb, xx, r) == 0
        assert lib.xc_verify_solution(C.byref(a), bb, xx, C.byref(out)) == 0
        berr = F(0)
        infinity = F(0)
        for i in range(n):
            products = [F(val[k]) * F(x[col[k]]) for k in range(ptr[i], ptr[i + 1])]
            residual = F(b[i]) - sum(products, F(0))
            expected = round_nearest(residual)
            assert bits(r[i]) == bits(expected) or r[i] == expected == 0, (i, r[i], expected)
            denominator = abs(F(b[i])) + sum(map(abs, products), F(0))
            backward = abs(residual) / denominator if denominator else F(0)
            berr = max(berr, backward)
            infinity = max(infinity, abs(residual))
            rows += 1
        assert is_upper(out.residual_inf_upper, infinity), (out.residual_inf_upper, infinity)
        assert is_upper(out.componentwise_backward_error_upper, berr), (
            out.componentwise_backward_error_upper,
            berr,
        )
        assert out.worst_row < n
        if math.isfinite(out.componentwise_backward_error_upper):
            max_excess = max(max_excess, F(out.componentwise_backward_error_upper) - berr)
        cases += 1
        return list(r), out

    # b - round(A*x) incorrectly becomes zero; exact residual is 2^-104.
    a = 1 + 2**-52
    x = 1 - 2**-52
    assert 1 - a * x == 0
    r, cert = check(1, [0, 1], [0], [a], [1], [x])
    assert r[0] == 2**-104
    # Cancellation of overflowing products, underflow, zero denominator,
    # unsorted/duplicate entries, and a completely empty row are all legal.
    check(1, [0, 3], [0, 0, 0], [1e308, 1, -1e308], [0], [1e308])
    check(1, [0, 1], [0], [value(1)], [0], [0.5])
    check(1, [0, 0], [], [], [0], [0])
    check(3, [0, 3, 3, 5], [2, 0, 2, 1, 1], [1e300, 1, -1e300, 3, -3], [1, 0, 0], [1, 1, 1])
    for trial in range(600):
        n = rng.randrange(1, 10)
        ptr = [0]
        col = []
        vals = []

        def finite_random():
            if trial % 3 == 0:
                return rng.uniform(-10, 10)
            return value(rng.getrandbits(64) & ~(0x7FF << 52) | rng.randrange(2047) << 52)

        x = [finite_random() for _ in range(n)]
        b = [finite_random() for _ in range(n)]
        for i in range(n):
            for _ in range(rng.randrange(0, 15)):
                col.append(rng.randrange(n))
                vals.append(finite_random())
            ptr.append(len(vals))
        check(n, ptr, col, vals, b, x)
        # Exact sums must be invariant under each row's storage order.
        if trial % 10 == 0:
            before, _ = check(n, ptr, col, vals, b, x)
            for i in range(n):
                pairs = list(zip(col[ptr[i] : ptr[i + 1]], vals[ptr[i] : ptr[i + 1]]))
                rng.shuffle(pairs)
                col[ptr[i] : ptr[i + 1]] = [p[0] for p in pairs]
                vals[ptr[i] : ptr[i + 1]] = [p[1] for p in pairs]
            after, _ = check(n, ptr, col, vals, b, x)
            assert list(map(bits, before)) == list(map(bits, after))
    # NaNs, infinities, malformed CSR and invalid pointers are rejected.
    p = (C.c_size_t * 2)(0, 1)
    c = (C.c_size_t * 1)(0)
    v = (C.c_double * 1)(1)
    b = (C.c_double * 1)(1)
    x = (C.c_double * 1)(1)
    out = Certificate()
    m = Matrix(1, 1, p, c, v)
    invalid = 0
    for arr in (b, x, v):
        for bad in (math.inf, -math.inf, math.nan):
            arr[0] = bad
            assert lib.xc_verify_solution(C.byref(m), b, x, C.byref(out)) == 2
            invalid += 1
        arr[0] = 1
    c[0] = 1
    assert lib.xc_verify_solution(C.byref(m), b, x, C.byref(out)) == 2
    invalid += 1
    c[0] = 0
    p[0] = 1
    assert lib.xc_verify_solution(C.byref(m), b, x, C.byref(out)) == 2
    invalid += 1
    p[0] = 0
    assert lib.xc_verify_solution(None, b, x, C.byref(out)) == 2
    invalid += 1
    # The same independent test rejects the previous zero residual.
    assert not is_upper(0, F(1, 2**104))
    report = {
        "passed": True,
        "cases": cases,
        "rows": rows,
        "invalid_cases": invalid,
        "oracle": "Python Fraction exact binary64 inputs, products, sums and ratios",
        "false_zero_regression": {
            "ordinary_residual": 0,
            "exact_residual_hex": float(2**-104).hex(),
            "certificate_upper": cert.componentwise_backward_error_upper,
        },
        "negative_control_rejected": True,
        "command": cmd,
        "sources": {
            p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
            for p in sources + ["include/xc_verify.h", "tests/test_verify.py"]
        },
    }
    dest = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    dest.mkdir(exist_ok=True)
    (dest / "residual_validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print("RESIDUAL_CERTIFICATE_PASS", cases, "cases", rows, "rows", invalid, "invalid", flush=True)


if __name__ == "__main__":
    main()
