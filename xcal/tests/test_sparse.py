#!/usr/bin/env python3
"""Independent exact-row and SPD/IC(0) tests, including rejection controls."""
import argparse, ctypes as C, hashlib, json, math, random, struct, sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from prepare_sparse import convert

D = C.c_double
Z = C.c_size_t
P = C.POINTER(D)


class CSR(C.Structure):
    _fields_ = [("n", Z), ("nnz", Z), ("row", C.POINTER(Z)), ("column", C.POINTER(Z)), ("value", P)]


class Result(C.Structure):
    _fields_ = [("iterations", Z), ("residual", D), ("status", C.c_int)]


def matrix(rows):
    ptr = [0]
    col = []
    val = []
    for row in rows:
        for j, v in row:
            col.append(j)
            val.append(v)
        ptr.append(len(col))
    backing = ((Z * len(ptr))(*ptr), (Z * len(col))(*col), (D * len(val))(*val))
    return CSR(len(rows), len(col), *backing), backing


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--library", type=Path, required=True)
    a = p.parse_args()
    lib = C.CDLL(str(a.library.resolve()))
    lib.xc_spmv_exact.argtypes = [C.POINTER(CSR), P, P]
    lib.xc_sparse_pcg.argtypes = [C.POINTER(CSR), P, P, C.c_int, D, D, Z, P, Z, C.POINTER(Result)]
    rng = random.Random(20389)
    rows_checked = 0
    for n in (1, 31, 32, 33, 65, 129):
        values = [math.ldexp(rng.uniform(-1, 1), rng.randrange(-500, 500)) for _ in range(n)]
        x = [math.ldexp(rng.uniform(-1, 1), rng.randrange(-100, 100)) for _ in range(n)]
        if n >= 3:
            values[:3] = [1e308, 1, -1e308]
            x[:3] = [1e308, 1, 1e308]
        expected = float(sum((Fraction(v) * Fraction(y) for v, y in zip(values, x)), Fraction()))
        row = list(enumerate(values))
        reference = None
        for _ in range(6):
            rng.shuffle(row)
            m, backing = matrix([row] + [[] for _ in range(n - 1)])
            output = (D * n)()
            assert lib.xc_spmv_exact(C.byref(m), (D * n)(*x), output) == 0
            bits = struct.pack("<d", output[0])
            assert bits == struct.pack("<d", expected)
            if reference is not None:
                assert bits == reference
            reference = bits
            assert all(v == 0 for v in list(output)[1:])
            rows_checked += 1
    cases = 0
    for n in (2, 7, 19, 37):
        # Symmetric strictly diagonally dominant matrices guarantee SPD.
        dense = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i):
                if rng.random() < 0.25:
                    dense[i][j] = dense[j][i] = rng.uniform(-1, 1)
        for i in range(n):
            dense[i][i] = 1 + sum(abs(v) for v in dense[i])
        truth = [rng.uniform(-1, 1) for _ in range(n)]
        b = [math.fsum(v * t for v, t in zip(row, truth)) for row in dense]
        rows = [[(j, v) for j, v in enumerate(row) if v] for row in dense]
        m, backing = matrix(rows)
        for mode in (0, 1):
            output = (D * n)()
            work = (D * (6 * n + (m.nnz if mode else 0)))()
            r = Result()
            st = lib.xc_sparse_pcg(
                C.byref(m), (D * n)(*b), output, mode, 0, 1e-12, 500, work, len(work), C.byref(r)
            )
            assert st == 0, (n, mode, st)
            assert max(abs(output[i] - truth[i]) for i in range(n)) < 1e-10
            exact_res = [
                float(
                    Fraction(b[i])
                    - sum((Fraction(v) * Fraction(output[j]) for j, v in rows[i]), Fraction())
                )
                for i in range(n)
            ]
            assert math.hypot(*exact_res) <= 1.1e-12 * math.hypot(*b)
            cases += 1
            assert (
                lib.xc_sparse_pcg(
                    C.byref(m),
                    (D * n)(*b),
                    output,
                    mode,
                    0,
                    1e-12,
                    500,
                    work,
                    len(work) - 1,
                    C.byref(r),
                )
                == 2
            )
        short = (D * n)()
        r = Result()
        work = (D * (6 * n + m.nnz))()
        st = lib.xc_sparse_pcg(
            C.byref(m), (D * n)(*b), short, 0, 0, 1e-14, 1, work, len(work), C.byref(r)
        )
        assert st in (0, 3)
        if st == 3:
            assert r.iterations == 1 and r.residual > 0
    # Zero-fill factorization is exact for this tridiagonal SPD matrix.
    n = 23
    rows = [
        [(j, 4.0 if j == i else -1.0) for j in range(max(0, i - 1), min(n, i + 2))]
        for i in range(n)
    ]
    m, backing = matrix(rows)
    out = (D * n)()
    work = (D * (6 * n + m.nnz))()
    r = Result()
    assert (
        lib.xc_sparse_pcg(
            C.byref(m), (D * n)(*[1.0] * n), out, 1, 0, 1e-12, 100, work, len(work), C.byref(r)
        )
        == 0
    )
    assert r.iterations == 1
    bad, keep = matrix([[(0, 1.0), (1, 2.0)], [(0, 2.0), (1, 1.0)]])
    assert (
        lib.xc_sparse_pcg(
            C.byref(bad), (D * 2)(1, 1), (D * 2)(), 1, 0, 1e-8, 100, (D * 16)(), 16, C.byref(r)
        )
        == 1
    )
    malformed, keep = matrix([[(1, 1.0), (0, 2.0)], [(1, 2.0)]])
    assert (
        lib.xc_sparse_pcg(
            C.byref(malformed),
            (D * 2)(1, 1),
            (D * 2)(),
            1,
            0,
            1e-8,
            100,
            (D * 15)(),
            15,
            C.byref(r),
        )
        == 2
    )
    raw, arrays = convert(
        b"%%MatrixMarket matrix coordinate real symmetric\n2 2 4\n1 1 2\n2 1 -1\n2 2 1\n2 2 1\n"
    )
    assert (
        arrays == ([0, 2, 4], [0, 1, 0, 1], [2.0, -1.0, -1.0, 2.0], [1.0, 1.0])
        and raw[:8] == b"XCSR64\0\1"
    )
    report = {
        "passed": True,
        "exact_row_permutations": rows_checked,
        "spd_solves": cases,
        "ic0_tridiagonal_iterations": 1,
        "negative_controls": [
            "insufficient workspace",
            "iteration capacity",
            "nonpositive IC(0) pivot",
            "unsorted IC(0) CSR",
        ],
        "sources": {
            p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
            for p in [
                "src/linalg/xc_sparse.c",
                "include/xc_sparse.h",
                "tests/test_sparse.py",
                "tools/prepare_sparse.py",
            ]
        },
    }
    (ROOT / "build/sparse").mkdir(exist_ok=True)
    (ROOT / "build/sparse/validation.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
