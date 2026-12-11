#!/usr/bin/env python3
"""Check the exact software opponents against Fraction, including zero sums.

The host shim implements only the scalar FMA interface. Target replay tests
the same adapters with the clocked CVFPU. Guard padding makes a wrong fallback
pointer observable without depending on a crash or uninitialized memory.
"""
import argparse
import ctypes as C
import hashlib
import json
import os
from pathlib import Path
import random
import struct
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tests'))
from test_acc import bits, number, oracle


def cases():
    rows = [[], [(1., 1.), (-1., 1.)], [(3., 7.), (-7., 3.)],
            [(2.**52, 1.), (1., 1.), (-2.**52, 1.), (-1., 1.)],
            [(-0., 1.)] * 8, [(0., -1.), (-0., -1.)],
            [(1e300, 1e300), (1., 1.), (-1e300, 1e300)],
            [(number(1), .5)] * 8]
    rng = random.Random(20261211)
    for i in range(120):
        row = [(rng.uniform(-10, 10), rng.uniform(-10, 10))
               for _ in range(rng.randrange(1, 40))]
        if i % 2 == 0:
            row += [(-x, y) for x, y in row]
            rng.shuffle(row)
        rows.append(row)
    return rows



def wide_cases():
    """Exercise special values and both sides of the TwoProduct range guard."""
    rng = random.Random(2026121102)
    special = (0, 1, 2, 0x000fffffffffffff, 0x0010000000000000,
               0x3ff0000000000000, 0x7fefffffffffffff,
               0x7ff0000000000000, 0x7ff8000000000001)
    rows = []
    for a in special:
        for b in special:
            for sign in (0, 1 << 63):
                rows.append([(number(a ^ sign), number(b)),
                             (number(a ^ sign ^ (1 << 63)), number(b))])
    for _ in range(1500):
        row = []
        for _ in range(rng.choice((1, 2, 3, 8, 32))):
            ea = rng.randrange(2047)
            eb = min(2046, max(0, rng.choice((rng.randrange(2047),
                     2046-ea-970, 2046-ea+970, 2046-ea-971, 2046-ea+971))))
            a = (rng.randrange(2) << 63) | (ea << 52) | rng.getrandbits(52)
            b = (rng.randrange(2) << 63) | (eb << 52) | rng.getrandbits(52)
            if rng.randrange(8) == 0:
                a = 0
            row.append((number(a), number(b)))
        if rng.randrange(2):
            row += [(-a, b) for a, b in row]
        rows.append(row)
    return rows


def array(values, stride):
    size = max(1, len(values)) * max(1, abs(stride))
    data = (C.c_double * (3 * size + 4))(*([7.] * (3 * size + 4)))
    start = size + 1 + (size - 1 if stride < 0 else 0)
    for i, value in enumerate(values):
        data[start + i * stride] = value
    return data, C.cast(C.byref(data, start * C.sizeof(C.c_double)), C.POINTER(C.c_double))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--wide-range', action='store_true', help='Also stress exceptional values and product-range boundaries')
    args = parser.parse_args()
    build = ROOT / 'build/review/exact_competitors'
    build.mkdir(parents=True, exist_ok=True)
    shim = build / 'host_fma.h'
    shim.write_text('''#include "xc_acc.h"
#define XC_FMA_H
static double host_sum;
static inline void xc_fma_clear(void) { host_sum=0; }
static inline void xc_fma_set(uint64_t v) { host_sum=xc_bits_double(v); }
static inline void xc_fma_product(uint64_t a,uint64_t b) {
    host_sum=__builtin_fma(xc_bits_double(a),xc_bits_double(b),host_sum);
}
static inline uint64_t xc_fma_read(void) { return xc_double_bits(host_sum); }
''')
    reports = []
    rows = wide_cases() if args.wide_range else cases()
    for adapter in ('fma_adapter', 'fpe_adapter', 'fpe_lazy_adapter'):
        for length in ([0] if adapter == 'fma_adapter' else [1, 2, 4, 8]):
            name = f'{adapter}{length}'
            target = build / (name + ('.dll' if os.name == 'nt' else '.so'))
            cmd = [os.environ.get('CC', 'gcc'), '-O3', '-std=c11', '-shared',
                   '-fPIC', '-ffp-contract=off', '-fno-fast-math', '-Iinclude',
                   '-Ivendor/xsum', '-include', str(shim),
                   '-DXCAL_BENCH_REDUCTION=6', f'-DXCAL_FPE_LENGTH={length}',
                   f'tools/{adapter}.c', 'src/xc_acc.c', 'vendor/xsum/xsum.c',
                   '-lm', '-o', str(target)]
            subprocess.run(cmd, cwd=ROOT, check=True)
            lib = C.CDLL(str(target))
            fn = lib.xc_fma_dot
            fn.restype = C.c_double
            fn.argtypes = [C.POINTER(C.c_double), C.c_ssize_t,
                           C.POINTER(C.c_double), C.c_ssize_t, C.c_size_t]
            failures = []
            count = 0
            for case_id, row in enumerate(rows):
                for sx, sy in ((1, 1), (2, 3), (-1, -2), (0, 1), (1, 0)):
                    x = [pair[0] for pair in row]
                    y = [pair[1] for pair in row]
                    if sx == 0 and x:
                        x = [x[0]] * len(row)
                    if sy == 0 and y:
                        y = [y[0]] * len(row)
                    ax, px = array(x, sx)
                    ay, py = array(y, sy)
                    actual = bits(fn(px, sx, py, sy, len(row)))
                    expected = oracle([(bits(a), bits(b)) for a, b in zip(x, y)], 0)[0]
                    count += 1
                    if actual != expected:
                        failures.append({'case': case_id, 'strides': [sx, sy],
                                         'actual': hex(actual), 'expected': hex(expected)})
            reports.append({'method': name, 'cases': count, 'failures': failures,
                            'source_sha256': hashlib.sha256((ROOT / f'tools/{adapter}.c').read_bytes()).hexdigest()})
            print(name, count, 'cases', len(failures), 'failures', flush=True)
    result = {'passed': all(not row['failures'] for row in reports), 'runs': reports,
              'case_family': 'wide_range' if args.wide_range else 'cancellation',
              'test_source_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest()}
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + '\n')
    if not result['passed']:
        sys.exit(1)


if __name__ == '__main__':
    main()
