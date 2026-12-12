"""Exact-rational checks for CSR data, solution vectors and certificates."""

import math
import struct
from fractions import Fraction as F


def need(condition, message):
    if not condition:
        raise AssertionError(message)


def matrix(raw):
    need(raw[:8] == b"XCSR64\0\1", "XCSR header")
    n, nz = struct.unpack_from("<II", raw, 8)
    at = 16

    def take(kind, count):
        nonlocal at
        v = struct.unpack_from("<" + str(count) + kind, raw, at)
        at += struct.calcsize(kind) * count
        return v

    row, col, val, b = take("I", n + 1), take("I", nz), take("d", nz), take("d", n)
    need(at == len(raw) and row[0] == 0 and row[-1] == nz, "XCSR size/shape")
    return n, row, col, val, b


def solution(raw):
    lines = [s for s in raw.decode().splitlines() if s.strip() and not s.lstrip().startswith("%")]
    n, m = map(int, lines[0].split())
    x = [float(v) for s in lines[1:] for v in s.split()]
    need(m == 1 and len(x) == n and all(map(math.isfinite, x)), "Solution shape/values")
    return x


def binary64(values):
    """Compare represented bits, including the sign of zero."""
    return struct.pack("<" + str(len(values)) + "d", *values)


def exact(raw, x):
    n, row, col, val, b = matrix(raw)
    need(len(x) == n, "Dimension mismatch")
    fx = list(map(F, x))
    residual = []
    infinity = F(0)
    backward = F(0)
    for i in range(n):
        products = [F(val[k]) * fx[col[k]] for k in range(row[i], row[i + 1])]
        r = F(b[i]) - sum(products, F(0))
        denominator = abs(F(b[i])) + sum(map(abs, products), F(0))
        infinity = max(infinity, abs(r))
        backward = max(backward, abs(r) / denominator if denominator else F(0))
        residual.append(float(r))
    return struct.pack("<" + str(n) + "d", *residual), infinity, backward


def bound_checks(report, rinfinity, backward):
    need(
        report["residual_inf_upper"] is not None and F(report["residual_inf_upper"]) >= rinfinity,
        "Residual bound is too small",
    )
    need(
        report["backward_error_upper"] is not None
        and F(report["backward_error_upper"]) >= backward,
        "Backward-error bound is too small",
    )
    need(
        report["certificate_passed"] == (report["backward_error_upper"] <= report["threshold"]),
        "Incorrect acceptance decision",
    )
