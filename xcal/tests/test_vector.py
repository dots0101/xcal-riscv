#!/usr/bin/env python3
"""Independent mathematical, rational and high-precision validation."""
import argparse, ctypes as C, json, math, random, sys
from fractions import Fraction
from pathlib import Path
import mpmath as mp
import scipy
from scipy.integrate import quad_vec, quad

ROOT = Path(__file__).resolve().parents[1]
D = C.c_double
Z = C.c_size_t
P = C.POINTER(D)


class Interval(C.Structure):
    _fields_ = [("a", D), ("b", D)]


class Workspace(C.Structure):
    _fields_ = [
        ("interval", C.POINTER(Interval)),
        ("data", P),
        ("capacity", Z),
        ("data_count", Z),
    ]


class Result(C.Structure):
    _fields_ = [("evaluations", Z), ("intervals", Z), ("status", C.c_int)]


class ScalarResult(C.Structure):
    _fields_ = [
        ("value", D),
        ("error", D),
        ("evaluations", Z),
        ("intervals", Z),
        ("status", C.c_int),
    ]


class Dual(C.Structure):
    _fields_ = [("v", D), ("d", D), ("active", C.c_uint)]


class CSR(C.Structure):
    _fields_ = [
        ("n", Z),
        ("nnz", Z),
        ("row", C.POINTER(Z)),
        ("column", C.POINTER(Z)),
        ("value", P),
    ]


class SolverResult(C.Structure):
    _fields_ = [("iterations", Z), ("residual", D), ("status", C.c_int)]


VF = C.CFUNCTYPE(C.c_int, D, P, Z, C.c_void_p)
EF = C.CFUNCTYPE(D, D, D, D, C.c_void_p)
AD = C.CFUNCTYPE(C.c_int, C.POINTER(Dual), Z, C.POINTER(Dual), Z, C.c_void_p)


def arr(values):
    return (D * len(values))(*values)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--output", type=Path, default=ROOT / "build/vector.json")
    a = p.parse_args()
    lib = C.CDLL(str(a.library.resolve()))
    mp.mp.dps = 90
    rng = random.Random(6183)
    checks = []
    lib.xc_gemm.argtypes = [Z, Z, Z, P, Z, P, Z, P, Z]
    for case in range(120):
        n, k, m = [rng.randrange(1, 10) for _ in range(3)]
        lda = k + 2
        ldb = m + 3
        ldc = m + 1
        aa = [math.ldexp(rng.uniform(-1, 1), rng.randrange(-100, 100)) for _ in range(n * lda)]
        bb = [math.ldexp(rng.uniform(-1, 1), rng.randrange(-100, 100)) for _ in range(k * ldb)]
        out = arr([987.0] * (n * ldc))
        assert lib.xc_gemm(n, m, k, arr(aa), lda, arr(bb), ldb, out, ldc) == 0
        for i in range(n):
            for j in range(m):
                ref = float(
                    sum(
                        (Fraction(aa[i * lda + t]) * Fraction(bb[t * ldb + j]) for t in range(k)),
                        Fraction(),
                    )
                )
                assert out[i * ldc + j] == ref, (case, i, j, out[i * ldc + j], ref)
            assert out[i * ldc + m] == 987
    checks.append(
        {
            "name": "strided GEMM",
            "cases": 120,
            "oracle": "exact rational products, one final rounding",
        }
    )
    lib.xc_integrate_vector.argtypes = [
        VF,
        C.c_void_p,
        Z,
        D,
        D,
        P,
        D,
        Z,
        C.POINTER(Workspace),
        P,
        P,
        C.POINTER(Result),
    ]
    lib.xc_integrate_vector_improper.argtypes = [
        VF,
        C.c_void_p,
        Z,
        D,
        C.c_int,
        D,
        C.c_int,
        P,
        D,
        Z,
        C.POINTER(Workspace),
        P,
        P,
        C.POINTER(Result),
        P,
        Z,
    ]

    def integrate(name, functions, lo, hi, reference, improper=False, absolute_tolerance=None):
        m = len(functions)
        cap = 512
        storage = arr([0] * ((2 * cap + 15) * m))
        interval = (Interval * cap)()
        w = Workspace(interval, storage, cap, len(storage))
        v = arr([0] * m)
        e = arr([0] * m)
        at = arr(absolute_tolerance or [1e-11] * m)
        r = Result()
        calls = [0]

        @VF
        def callback(x, y, m, ctx):
            calls[0] += 1
            for j, f in enumerate(functions):
                y[j] = f(x)
            return 0

        if improper:
            tmp = arr([0] * (3 * m))
            status = lib.xc_integrate_vector_improper(
                callback,
                None,
                m,
                0,
                -1 if lo == -math.inf else 0,
                0,
                1 if hi == math.inf else 0,
                at,
                1e-11,
                40000,
                C.byref(w),
                v,
                e,
                C.byref(r),
                tmp,
                len(tmp),
            )
        else:
            status = lib.xc_integrate_vector(
                callback,
                None,
                m,
                lo,
                hi,
                at,
                1e-11,
                40000,
                C.byref(w),
                v,
                e,
                C.byref(r),
            )
        assert status == 0, (name, status, list(v), list(e))
        assert calls[0] == r.evaluations
        for j, ref in enumerate(reference):
            assert abs(v[j] - ref) < max(1e-11, abs(ref) * 1e-11), (name, j, v[j], ref)
        import numpy as np

        scipy_value, scipy_error, info = quad_vec(
            lambda x: np.array([f(x) for f in functions]),
            lo,
            hi,
            epsabs=1e-11,
            epsrel=1e-11,
            full_output=True,
        )
        checks.append(
            {
                "name": name,
                "value": list(v),
                "error_estimate": list(e),
                "reference": [float(x) for x in reference],
                "evaluations": r.evaluations,
                "scipy_evaluations": info.neval,
                "scipy_value": scipy_value.tolist(),
                "note": "Evaluation counts are not cycle speedups; policies and estimators differ.",
            }
        )

        # An explicit callback failure must propagate, not report convergence.
        @VF
        def fail(x, y, m, ctx):
            return 1

        assert (
            lib.xc_integrate_vector(
                fail, None, m, 0, 1, at, 1e-11, 100, C.byref(w), v, e, C.byref(r)
            )
            == 1
        )
        bad = Workspace(interval, storage, cap, len(storage) - 1)
        assert (
            lib.xc_integrate_vector(
                callback, None, m, 0, 1, at, 1e-11, 100, C.byref(bad), v, e, C.byref(r)
            )
            == 2
        )

    # Variable-density quadratic finite-element mass matrix, all 9 entries
    # share coefficient evaluations; useful in 1D diffusion/wave discretization.
    basis = [
        lambda x: 2 * x * x - 3 * x + 1,
        lambda x: 4 * x * (1 - x),
        lambda x: 2 * x * x - x,
    ]
    fs = [
        lambda x, i=i, j=j: math.exp(0.7 * x) * basis[i](x) * basis[j](x)
        for i in range(3)
        for j in range(3)
    ]
    refs = [
        mp.quad(
            lambda x, i=i, j=j: mp.exp(mp.mpf(".7") * x) * basis[i](x) * basis[j](x),
            [0, 1],
        )
        for i in range(3)
        for j in range(3)
    ]
    integrate("finite element mass matrix", fs, 0, 1, refs)
    integrate(
        "multiple scales and reversed interval",
        [lambda x: 1e6 * math.sin(x), lambda x: math.exp(x), lambda x: x**8],
        1,
        -1,
        [0, -2 * mp.sinh(1), mp.mpf(-2) / 9],
        absolute_tolerance=[2e-8, 1e-11, 1e-11],
    )
    integrate(
        "improper exponential moments",
        [
            lambda x: math.exp(-x),
            lambda x: x * math.exp(-x),
            lambda x: x * x * math.exp(-x),
        ],
        0,
        math.inf,
        [1, 1, 2],
        True,
    )
    integrate(
        "ordinary whole-line Gaussian moments",
        [
            lambda x: math.exp(-x * x),
            lambda x: x * math.exp(-x * x),
            lambda x: x * x * math.exp(-x * x),
        ],
        -math.inf,
        math.inf,
        [mp.sqrt(mp.pi), 0, mp.sqrt(mp.pi) / 2],
        True,
    )
    lib.xc_integrate_tanh_sinh.argtypes = [
        EF,
        C.c_void_p,
        D,
        D,
        D,
        D,
        C.c_uint,
        Z,
        C.POINTER(ScalarResult),
    ]
    for name, fn, ref in [
        ("inverse square root", lambda x, da, db: 1 / math.sqrt(da), mp.mpf(2)),
        ("log endpoint", lambda x, da, db: math.log(da), mp.mpf(-1)),
        (
            "beta two endpoints",
            lambda x, da, db: 1 / math.sqrt(da) / math.sqrt(db),
            mp.pi,
        ),
        (
            "fractional beta",
            lambda x, da, db: da ** (-0.7) * db ** (-0.2),
            mp.beta(mp.mpf(".3"), mp.mpf(".8")),
        ),
    ]:

        @EF
        def endpoint(x, da, db, ctx):
            return fn(x, da, db)

        r = ScalarResult()
        status = lib.xc_integrate_tanh_sinh(
            endpoint, None, 0, 1, 1e-11, 1e-11, 11, 100000, C.byref(r)
        )
        assert status == 0, (name, status, r.value, r.error)
        assert abs(r.value - ref) < 1e-10, (name, r.value, ref)
        checks.append(
            {
                "name": name,
                "value": r.value,
                "reference": float(ref),
                "estimated_error": r.error,
                "evaluations": r.evaluations,
            }
        )
    lib.xc_jvp.argtypes = [AD, C.c_void_p, P, P, Z, Z, P, P, C.POINTER(Dual), Z]
    lib.xc_jacobian.argtypes = [AD, C.c_void_p, P, Z, Z, P, P, C.POINTER(Dual), Z]

    # A callback supplies known dual algebra; cross-check API seeds and layout.
    @AD
    def ad(x, n, y, m, ctx):
        y[0] = Dual(
            x[0].v * x[1].v + math.sin(x[2].v),
            x[0].d * x[1].v + x[0].v * x[1].d + math.cos(x[2].v) * x[2].d,
            1,
        )
        y[1] = Dual(x[0].v * x[0].v + x[2].v, x[0].v * 2 * x[0].d + x[2].d, 1)
        return 0

    for k in range(100):
        x = [rng.uniform(-3, 3) for _ in range(3)]
        d = [rng.uniform(-2, 2) for _ in range(3)]
        w = (Dual * 5)()
        v = arr([0] * 2)
        j = arr([0] * 6)
        t = arr([0] * 2)
        assert lib.xc_jacobian(ad, None, arr(x), 3, 2, v, j, w, 5) == 0
        expected = [x[1], x[0], math.cos(x[2]), 2 * x[0], 0, 1]
        assert list(j) == expected
        assert lib.xc_jvp(ad, None, arr(x), arr(d), 3, 2, v, t, w, 5) == 0
        for i in range(2):
            assert abs(t[i] - sum(expected[3 * i + k] * d[k] for k in range(3))) < 1e-13
    checks.append({"name": "Jacobian and JVP", "cases": 100})
    lib.xc_integrate_vector_pv.argtypes = [
        VF,
        C.c_void_p,
        Z,
        D,
        D,
        P,
        P,
        Z,
        P,
        D,
        Z,
        C.POINTER(Workspace),
        P,
        P,
        C.POINTER(Result),
    ]
    for pole in [-0.8, -0.1, 0, 0.25, 0.9]:
        cap = 128
        m = 2
        storage = arr([0] * ((2 * cap + 15) * m))
        iw = (Interval * cap)()
        w = Workspace(iw, storage, cap, len(storage))
        v = arr([0] * m)
        e = arr([0] * m)
        r = Result()
        residue = arr([math.exp(pole), pole * pole])

        @VF
        def regular(x, y, m, ctx):
            t = x - pole
            y[0] = math.exp(pole) * (math.expm1(t) / t if t else 1)
            y[1] = x + pole
            return 0

        st = lib.xc_integrate_vector_pv(
            regular,
            None,
            m,
            -1,
            1,
            arr([pole]),
            residue,
            1,
            arr([1e-11] * m),
            1e-11,
            10000,
            C.byref(w),
            v,
            e,
            C.byref(r),
        )
        assert st == 0, (pole, st)
        for j, fn in enumerate([math.exp, lambda x: x * x]):
            ref, err = quad(fn, -1, 1, weight="cauchy", wvar=pole, epsabs=1e-12, epsrel=1e-12)
            assert abs(v[j] - ref) < 1e-11, (pole, j, v[j], ref)
    checks.append(
        {
            "name": "Cauchy principal values at five poles, two numerators",
            "oracle": "SciPy QUADPACK QAWC",
            "cases": 10,
        }
    )
    lib.xc_pcg.argtypes = [C.POINTER(CSR), P, P, D, D, Z, P, Z, C.POINTER(SolverResult)]
    import numpy as np
    from scipy.sparse import csr_matrix
    from scipy.sparse.linalg import spsolve

    nrng = np.random.default_rng(63921)
    for case in range(32):
        n = 48 if case == 31 else rng.randrange(2, 16)
        q = nrng.normal(size=(n, n))
        dense = q.T @ q + np.eye(n) * 2
        sparse = csr_matrix(dense)
        row = (Z * (n + 1))(*sparse.indptr)
        col = (Z * sparse.nnz)(*sparse.indices)
        data = arr(sparse.data)
        matrix = CSR(n, sparse.nnz, row, col, data)
        rhs = nrng.normal(size=n)
        b = arr(rhs)
        x = arr([0] * n)
        work = arr([0] * (6 * n))
        sr = SolverResult()
        st = lib.xc_pcg(C.byref(matrix), b, x, 1e-10, 1e-10, 400, work, len(work), C.byref(sr))
        assert st == 0, (case, st, sr.iterations, sr.residual)
        reference = spsolve(sparse, rhs)
        assert np.max(np.abs(np.array(x) - reference)) < 1e-9
        true_residual = np.linalg.norm(dense @ np.array(x) - rhs)
        assert true_residual < max(1e-10, 1e-10 * np.linalg.norm(rhs)) * 1.01
        assert abs(true_residual - sr.residual) < 1e-12
    # A malformed row range must fail before dereferencing untrusted columns.
    saved = row[1]
    row[1] = sparse.nnz + 1
    assert lib.xc_pcg(C.byref(matrix), b, x, 1e-10, 1e-10, 400, work, len(work), C.byref(sr)) == 2
    row[1] = saved
    checks.append(
        {
            "name": "Jacobi PCG, true residual checks",
            "cases": 32,
            "oracle": "SciPy sparse direct solve",
            "largest_dimension": 48,
        }
    )
    # Divergence and insufficient precision must not be labelled convergence.
    cap = 64
    m = 1
    storage = arr([0] * ((2 * cap + 15) * m))
    iw = (Interval * cap)()
    w = Workspace(iw, storage, cap, len(storage))
    v = arr([0])
    e = arr([0])
    r = Result()
    tmp = arr([0] * 3)
    at = arr([1e-10])

    @VF
    def divergent_tail(x, y, m, ctx):
        y[0] = 1 / (1 + x)
        return 0

    st = lib.xc_integrate_vector_improper(
        divergent_tail,
        None,
        1,
        0,
        0,
        0,
        1,
        at,
        1e-10,
        2000,
        C.byref(w),
        v,
        e,
        C.byref(r),
        tmp,
        3,
    )
    assert st in (1, 3, 5), (st, v[0], e[0])

    @VF
    def opposite_tails(x, y, m, ctx):
        y[0] = x / (1 + x * x)
        return 0

    st = lib.xc_integrate_vector_improper(
        opposite_tails,
        None,
        1,
        0,
        -1,
        0,
        1,
        at,
        1e-10,
        2000,
        C.byref(w),
        v,
        e,
        C.byref(r),
        tmp,
        3,
    )
    assert st in (1, 3, 5), "Ordinary integral silently replaced with symmetric PV"

    @VF
    def constant(x, y, m, ctx):
        y[0] = 1
        return 0

    st = lib.xc_integrate_vector(
        constant, None, 1, 0, 1, arr([1e-30]), 0, 100, C.byref(w), v, e, C.byref(r)
    )
    assert st in (3, 5), "Impossible requested precision reported as success"
    checks.append(
        {
            "name": "failure controls",
            "cases": 3,
            "coverage": [
                "divergent one-sided tail",
                "ordinary vs PV at infinity",
                "tolerance below binary64 error floor",
            ],
        }
    )
    st = lib.xc_integrate_vector(
        constant, None, 1, 0, 5e-324, arr([0]), 1e-4, 100, C.byref(w), v, e, C.byref(r)
    )
    assert st == 5, "An unrepresentable interior point must not return false zero success"
    sr = ScalarResult()

    @EF
    def tiny_constant(x, da, db, ctx):
        return 1

    assert (
        lib.xc_integrate_tanh_sinh(tiny_constant, None, 0, 5e-324, 0, 1e-4, 6, 1000, C.byref(sr))
        == 5
    )
    checks.append(
        {
            "name": "subnormal-width intervals",
            "cases": 2,
            "expected": "explicit precision failure",
        }
    )
    result = {
        "passed": True,
        "mpmath": mp.__version__,
        "scipy": scipy.__version__,
        "precision_digits": mp.mp.dps,
        "checks": checks,
    }
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
