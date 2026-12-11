#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Independent arbitrary-integer oracle and deterministic RTL regression.

No C model is imported. Python integers retain all intermediate precision;
math.isqrt specifies sqrt independently of the RTL digit-pair algorithm.
"""
import argparse
import itertools
import json
import math
from pathlib import Path
import random
import re
import subprocess
from collections import Counter

ROOT = Path(__file__).resolve().parents[1]
FRACTIONS = (8, 16, 24, 30)
MASK = (1 << 32) - 1
MIN, MAX = -(1 << 31), (1 << 31) - 1


def signed(x):
    x &= MASK
    return x - (1 << 32) if x >> 31 else x


def rne(value, shift):
    sign = -1 if value < 0 else 1
    q, r = divmod(abs(value), 1 << shift)
    half = 1 << (shift - 1)
    if r > half or (r == half and q & 1):
        q += 1
    return sign * q


def reference(op, fmt, a, b, c):
    f = FRACTIONS[fmt]
    if op in (4, 5):
        value=(a & MASK)*(b & MASK)+(c & MASK)
        return (value >> (32 if op == 5 else 0)) & MASK
    aa, bb, cc = map(signed, (a, b, c))
    if op == 3:
        return math.isqrt((a & MASK) << f)
    if op == 0:
        value, shift = aa * bb + (cc << f), f
    elif op == 1:
        value, shift = (aa - bb) * cc, f
    elif op == 2:
        value, shift = (aa + bb) * cc, f + 1
    else:
        raise ValueError(op)
    return min(MAX, max(MIN, rne(value, shift))) & MASK


def encode(op, fmt, rd=13, rs1=10, rs2=11, rs3=12, opcode=0x0b):
    return (rs3 << 27) | (fmt << 25) | (rs2 << 20) | (rs1 << 15) | (op << 12) | (rd << 7) | opcode


def vectors(random_count):
    rng = random.Random(0x5843414c)
    for fmt, f in enumerate(FRACTIONS):
        extreme = (MIN, MIN + 1, -1 - (1 << f), -(1 << f), -1, 0, 1,
                   (1 << f) - 1, 1 << f, MAX - 1, MAX)
        for op in range(3):
            for a, b, c in itertools.product(extreme, repeat=3):
                yield encode(op, fmt), a, b, c, reference(op, fmt, a, b, c), 0, 2
            # Stress ties and neighbors independently of the random vectors.
            shift = f + (op == 2)
            for q in (-65537, -17, -2, -1, 0, 1, 2, 17, 65537):
                for d in (-1, 0, 1):
                    numerator = (q << shift) + (1 << (shift - 1)) + d
                    if MIN <= numerator <= MAX:
                        a, b, c = (numerator, 1, 0) if op == 0 else (numerator, 0, 1)
                        yield encode(op, fmt), a, b, c, reference(op, fmt, a, b, c), 0, 2
            for _ in range(random_count):
                a, b, c = [rng.getrandbits(32) for _ in range(3)]
                yield encode(op, fmt), a, b, c, reference(op, fmt, a, b, c), 0, 2
            # Small and near-unit operands give non-saturated results, unlike
            # uniform random operands in low-fraction-bit formats.
            bound = min(MAX, 2 << f)
            for _ in range(random_count):
                a, b, c = [rng.randint(-bound, bound) for _ in range(3)]
                yield encode(op, fmt), a, b, c, reference(op, fmt, a, b, c), 0, 2
            for _ in range(random_count // 4):
                regs = [0] + [rng.getrandbits(32) for _ in range(31)]
                rs1, rs2, rs3, rd = [rng.randrange(32) for _ in range(4)]
                a, b, c = regs[rs1], regs[rs2], regs[rs3]
                yield encode(op, fmt, rd, rs1, rs2, rs3), a, b, c, reference(op, fmt, a, b, c), 0, 2
        inputs = {0, 1, 2, 3, MASK, MASK - 1, 1 << 31, (1 << 31) - 1}
        for k in range(32):
            for d in (-1, 0, 1):
                a = (1 << k) + d
                if 0 <= a <= MASK:
                    inputs.add(a)
        for _ in range(random_count * 2):
            inputs.add(rng.getrandbits(32))
        # Exercise each boundary near an integer output square, for samples
        # spanning the output domain. Rounding to input grids uses integers.
        maxroot = math.isqrt(MASK << f)
        for _ in range(random_count):
            root = rng.randrange(maxroot + 1)
            center = (root * root) >> f
            for d in (-1, 0, 1):
                if 0 <= center + d <= MASK:
                    inputs.add(center + d)
        for a in sorted(inputs):
            rd, rs1 = rng.randrange(32), rng.randrange(1, 32)
            yield encode(3, fmt, rd, rs1, 0, 0), a, 0, 0, reference(3, fmt, a, 0, 0), 0, (32 + f) // 2
        if fmt == 0:
            for op in (4, 5):
                for a,b,c in itertools.product((0,1,2,0x7fffffff,0x80000000,0xfffffffe,0xffffffff),repeat=3):
                    yield encode(op,fmt),a,b,c,reference(op,fmt,a,b,c),0,2
                for _ in range(random_count*2):
                    a,b,c=[rng.getrandbits(32) for _ in range(3)]
                    yield encode(op,fmt),a,b,c,reference(op,fmt,a,b,c),0,2
        for op in range(6 if fmt == 0 else 4, 8):
            yield encode(op, fmt), 1, 2, 3, 0, 1, 0
        for rs2, rs3 in ((1, 0), (0, 1), (1, 1), (31, 31)):
            yield encode(3, fmt, rs2=rs2, rs3=rs3), 1, 2, 3, 0, 1, 0
        for wrong_opcode in (0, 3, 0x13, 0x2b, 0x53, 0x7f):
            yield encode(0, fmt, opcode=wrong_opcode), 1, 2, 3, 0, 1, 0


def prove_rounding():
    """Cut the exact source rounding cones at their common 65-bit input.

    Exhaustive SAT proof is over 2^68 possible {accumulator,format,half}
    combinations. It does not need to enumerate multiply inputs or assume
    any bound narrower than a signed 65-bit accumulator.
    """
    modules = []
    for label, file, marker in (
        ('baseline_round', 'xcal_unit_magnitude.sv', '    reg [64:0] magnitude'),
        ('optimized_round', 'xcal_unit.sv', '    reg signed [64:0] quotient')):
        source = (ROOT / 'rtl' / file).read_text()
        start = source.index(marker)
        end = source.index('    // Restoring square root:', start)
        modules.append(f'module {label}(input signed [64:0] accum_value, input [1:0] format, input trap_half, output [31:0] result);\n' +
                       source[start:end] + '\nassign result=rounded_result;\nendmodule\n')
    modules.append('''module formal_rounding(input signed [64:0] value,
        input [1:0] format, input half, output equivalent);
        wire [31:0] baseline, optimized;
        baseline_round a(value,format,half,baseline);
        optimized_round b(value,format,half,optimized);
        assign equivalent=(baseline==optimized);
        endmodule
    ''')
    path = ROOT / 'build' / 'rounding_equivalence.sv'
    path.write_text('// SPDX-License-Identifier: MIT\n// Automatically extracted from the two source implementations.\n' + '\n'.join(modules))
    command = ('read_verilog -sv build/rounding_equivalence.sv; '
               'prep -top formal_rounding -flatten; '
               'sat -verify -prove equivalent 1 -show-inputs -show-outputs')
    log = ROOT / 'results' / 'rounding_formal.log'
    with log.open('w') as out:
        process = subprocess.run(['yosys', '-Q', '-T', '-p', command], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
    process.check_returncode()
    if 'SUCCESS' not in log.read_text():
        raise RuntimeError('SAT solver did not report SUCCESS')
    result = {'passed': True, 'method': 'Yosys SAT combinational equivalence',
              'property': 'Source-extracted magnitude and arithmetic-shift rounding outputs are equal',
              'unconstrained_input_bits': 68, 'combinations': str(1 << 68),
              'scope': 'All signed 65-bit accumulator values, all four formats, both trap-half values; not a sequential proof of the complete unit.'}
    (ROOT / 'results' / 'rounding_formal.json').write_text(json.dumps(result, indent=2) + '\n')
    print('PASS formal rounding equivalence: all 2^68 input combinations')


def synthesize():
    summaries = {}
    for variant, top, source in (
        ('magnitude', 'xcal_unit_magnitude', 'xcal_unit_magnitude.sv'),
        ('optimized', 'xcal_unit', 'xcal_unit.sv')):
        command = (f'read_verilog -sv rtl/{source}; hierarchy -check -top {top}; '
                   f'proc; opt; check; stat; synth -top {top}; check; stat; '
                   f'write_json build/xcal_{variant}_synth.json')
        log = ROOT / 'results' / f'yosys_{variant}.log'
        with log.open('w') as out:
            process = subprocess.run(['yosys', '-Q', '-T', '-p', command], cwd=ROOT, stdout=out, stderr=subprocess.STDOUT)
        process.check_returncode()
        module = json.loads((ROOT / 'build' / f'xcal_{variant}_synth.json').read_text())['modules'][top]
        cells = Counter(c['type'] for c in module['cells'].values())
        summaries[variant] = {'generic_cells': sum(cells.values()), 'cells_by_type': dict(sorted(cells.items())),
                              'flip_flops': sum(n for cell, n in cells.items() if 'DFF' in cell),
                              'synthesis_check_problems': 0}
        if re.search(r'Found and reported [1-9][0-9]* problems', log.read_text()):
            raise RuntimeError(f'Synthesis check reported a problem in {variant}')
    base, opt = summaries['magnitude']['generic_cells'], summaries['optimized']['generic_cells']
    summaries['removed_cells'] = base - opt
    summaries['reduction_percent'] = 100.0 * (base - opt) / base
    summaries['mapping'] = 'Yosys synth / ABC default generic standard-cell mapping, no target technology library'
    summaries['not_measured'] = 'Physical silicon area, routed timing, energy and maximum clock frequency'
    summaries['yosys_version'] = subprocess.check_output(['yosys', '-V'], text=True).strip()
    (ROOT / 'results' / 'synthesis.json').write_text(json.dumps(summaries, indent=2) + '\n')
    print(f'PASS synthesis: {base} -> {opt} generic cells ({summaries["reduction_percent"]:.2f}% reduction)')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--random-count', type=int, default=800)
    parser.add_argument('--generate-only', action='store_true')
    parser.add_argument('--formal', action='store_true', help='SAT-prove source rounding optimization for all 68 input bits')
    parser.add_argument('--synth', action='store_true', help='Synthesize both equivalent implementations and compare generic cells')
    args = parser.parse_args()
    build, results = ROOT / 'build', ROOT / 'results'
    build.mkdir(exist_ok=True)
    results.mkdir(exist_ok=True)
    path = build / 'rtl_vectors.txt'
    count = 0
    distribution = {f'op{op}_F{f}': 0 for op in range(6) for f in FRACTIONS}
    with path.open('w') as out:
        for i, a, b, c, result, illegal, latency in vectors(args.random_count):
            out.write(f'{i:08x} {a & MASK:08x} {b & MASK:08x} {c & MASK:08x} {result & MASK:08x} {illegal} {latency}\n')
            count += 1
            if not illegal:
                distribution[f'op{(i >> 12) & 7}_F{FRACTIONS[(i >> 25) & 3]}'] += 1
    if args.generate_only:
        print(json.dumps({'vectors': count, 'path': str(path)}))
        return
    compile_cmd = ['iverilog', '-g2012', '-s', 'tb_xcal', '-o', str(build / 'xcal.vvp'),
                   str(ROOT / 'rtl/xcal_unit.sv'), str(ROOT / 'tests/tb_xcal.sv')]
    subprocess.run(compile_cmd, check=True, cwd=ROOT)
    sim = subprocess.run(['vvp', str(build / 'xcal.vvp'), f'+vectors={path}'],
                         capture_output=True, text=True, cwd=ROOT)
    (results / 'rtl_test.log').write_text(sim.stdout + sim.stderr)
    print(sim.stdout, end='')
    if sim.returncode:
        print(sim.stderr, end='')
        raise SystemExit(sim.returncode)
    match = re.search(r'PASS cases=(\d+) backpressure_checks=(\d+) cancellations=(\d+) cycles=(\d+)', sim.stdout)
    if not match:
        raise SystemExit('Simulator did not report completion')
    summary = {'passed': True, 'oracle': 'Python arbitrary integers + math.isqrt',
               'seed': '0x5843414c', 'vector_cases': count,
               **dict(zip(('cases', 'backpressure_checks', 'cancellations', 'cycles'), map(int, match.groups()))),
               'distribution': distribution,
               'latency_edges_after_accept': {'arithmetic': 2, 'illegal': 0,
                   'sqrt_F8': 20, 'sqrt_F16': 24, 'sqrt_F24': 28, 'sqrt_F30': 31},
               'handshake_note': 'Response transfer occurs on the next rising edge after first resp_valid when resp_ready=1.'}
    (results / 'rtl_test.json').write_text(json.dumps(summary, indent=2) + '\n')
    if args.formal:
        prove_rounding()
    if args.synth:
        synthesize()


if __name__ == '__main__':
    main()
