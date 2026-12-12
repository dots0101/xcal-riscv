#!/usr/bin/env python3
"""Independent Fraction oracle for every binary64 rounding mode."""
import argparse, ctypes as C, json, math, random, struct, sys
from fractions import Fraction
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Acc(C.Structure):
    _fields_ = [
        ("word", C.c_uint32 * 134),
        ("count", C.c_uint32),
        ("special", C.c_uint32),
        ("flags", C.c_uint32),
        ("operand_lo", C.c_uint32),
        ("operand_hi", C.c_uint32),
    ]


def bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def number(x):
    return struct.unpack("<d", struct.pack("<Q", x))[0]


MAX = Fraction.from_float(sys.float_info.max)
MIN_NORMAL = Fraction.from_float(sys.float_info.min)


def oracle(pairs, rm):
    total = Fraction(0)
    special = 0
    zeros = []
    nonzero = False
    for aa, bb in pairs:
        a, b = number(aa), number(bb)
        if math.isnan(a) or math.isnan(b):
            special |= 1
            if (math.isnan(a) and not aa & (1 << 51)) or (math.isnan(b) and not bb & (1 << 51)):
                special |= 2
        elif math.isinf(a) or math.isinf(b):
            if a == 0 or b == 0:
                special |= 3
            else:
                special |= 8 if ((aa ^ bb) >> 63) else 4
        elif a == 0 or b == 0:
            zeros.append((aa ^ bb) >> 63)
        else:
            nonzero = True
            total += Fraction.from_float(a) * Fraction.from_float(b)
    if special & 2 or special & 12 == 12:
        return 0x7FF8000000000000, 16
    if special & 1:
        return 0x7FF8000000000000, 0
    if special & 12:
        return (0xFFF0000000000000 if special & 8 else 0x7FF0000000000000), 0
    if not total:
        mixed_zero_signs = bool(zeros) and any(zeros) and not all(zeros)
        neg = (not nonzero and bool(zeros) and all(zeros)) or (
            (nonzero or mixed_zero_signs) and rm == 2
        )
        return (1 << 63 if neg else 0), 0
    neg = total < 0
    try:
        near = float(total)
    except OverflowError:
        near = -math.inf if neg else math.inf
    if math.isinf(near):
        # IEEE overflow depends on the rounded unbounded exponent. At the
        # halfway boundary RNE/RMM overflow, directed modes use their direction.
        out = near
        if rm == 1 or (rm == 2 and not neg) or (rm == 3 and neg):
            out = -sys.float_info.max if neg else sys.float_info.max
        flags = 1 if math.isfinite(out) and abs(total) < Fraction(1 << 1024) else 5
        return bits(out), flags
    nf = Fraction.from_float(near)
    if nf == total:
        return bits(near), 0
    lo = near if nf < total else math.nextafter(near, -math.inf)
    hi = near if nf > total else math.nextafter(near, math.inf)
    out = near
    if rm == 1:
        out = hi if neg else lo
    elif rm == 2:
        out = lo
    elif rm == 3:
        out = hi
    elif rm == 4 and math.isfinite(lo) and math.isfinite(hi):
        if total - Fraction.from_float(lo) == Fraction.from_float(hi) - total:
            out = lo if neg else hi
    # Directed overflow can occur even if nearest remains max finite.
    overflow = math.isinf(out) or abs(total) >= Fraction(1 << 1024)
    flags = 5 if overflow else 1 | (2 if abs(out) < sys.float_info.min else 0)
    return bits(out), flags


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--library", type=Path, required=True)
    ap.add_argument("--cases", type=int, default=4000)
    a = ap.parse_args()
    lib = C.CDLL(str(a.library.resolve()))
    lib.xc_acc_clear.argtypes = [C.POINTER(Acc)]
    lib.xc_acc_product_bits.argtypes = [C.POINTER(Acc), C.c_uint64, C.c_uint64]
    lib.xc_acc_round_bits.argtypes = [C.POINTER(Acc), C.c_int]
    lib.xc_acc_round_bits.restype = C.c_uint64
    cases = []
    edge = [
        0,
        1,
        2,
        0x8000000000000000,
        0x8000000000000001,
        0xFFFFFFFFFFFFF,
        0x10000000000000,
        bits(1),
        bits(-1),
        bits(2),
        bits(-2),
        bits(sys.float_info.max),
        bits(-sys.float_info.max),
        0x7FF0000000000000,
        0xFFF0000000000000,
        0x7FF0000000000001,
        0x7FF8000000000000,
    ]
    cases.extend([[(x, y)] for x in edge for y in edge])
    cases.append([])
    cases += [
        [(bits(1), bits(1)), (bits(2**-53), bits(1))],
        [(bits(1e300), bits(1e300)), (bits(1), bits(1)), (bits(-1e300), bits(1e300))],
        [(1, bits(0.5))],
        [(0x10000000000000, bits(1 - 2**-53))],
    ]
    # Directed overflow thresholds differ from nearest-even: a value just
    # below 2^1024 can round toward zero to max finite with only NX.
    for sign in (1, -1):
        for delta in (0.25, 0.5, 0.75, 1):
            cases.append(
                [
                    (bits(sign * sys.float_info.max), bits(1)),
                    (bits(sign * math.ldexp(delta, 971)), bits(1)),
                ]
            )
    cases += [[(bits(0.0), bits(1)), (bits(-0.0), bits(1))], [(bits(0.0), bits(1))] * 2]
    rng = random.Random(0x5843414C)
    for i in range(a.cases):
        pairs = [(rng.getrandbits(64), rng.getrandbits(64)) for _ in range(rng.randrange(1, 34))]
        if i % 3 == 0:
            pairs = [
                (x, y) for x, y in pairs if (x >> 52) & 2047 != 2047 and (y >> 52) & 2047 != 2047
            ]
            pairs += [(x ^ (1 << 63), y) for x, y in pairs]
            pairs.append((rng.getrandbits(64), bits(1)))
            rng.shuffle(pairs)
        cases.append(pairs)
    checks = products = 0
    for n, pairs in enumerate(cases):
        s = Acc()
        lib.xc_acc_clear(C.byref(s))
        for x, y in pairs:
            lib.xc_acc_product_bits(C.byref(s), x, y)
            products += 1
        for rm in range(5):
            actual = (lib.xc_acc_round_bits(C.byref(s), rm), s.flags)
            expected = oracle(pairs, rm)
            if actual != expected:
                raise AssertionError(
                    (n, rm, actual, expected, [(hex(x), hex(y)) for x, y in pairs])
                )
            checks += 1
    # Stateful API rejects a count overflow instead of wrapping silently.
    s = Acc()
    lib.xc_acc_clear(C.byref(s))
    s.count = 0xFFFFFFFF
    assert lib.xc_acc_product_bits(C.byref(s), bits(1), bits(1)) == -1
    assert lib.xc_acc_round_bits(C.byref(s), 0) == 0x7FF8000000000000 and s.flags == 16
    result = {
        "passed": True,
        "vector_cases": len(cases),
        "rounding_checks": checks,
        "products": products,
        "oracle": "Python Fraction from IEEE binary64 as_integer_ratio; Python correctly rounded conversion and nextafter",
        "rounding_modes": ["RNE", "RTZ", "RDN", "RUP", "RMM"],
        "seed": "0x5843414c",
    }
    (ROOT / "build/accumulator").mkdir(parents=True, exist_ok=True)
    (ROOT / "build/accumulator/oracle.json").write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
