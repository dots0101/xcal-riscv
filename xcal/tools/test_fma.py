#!/usr/bin/env python3
"""Check target software FMA against exact rational products and sums."""
import argparse
import json
import os
from pathlib import Path
import random
import subprocess
import sys

from build_cpu import digest
from test_calculus_hardware import compile_program

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_acc import bits, oracle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--library", type=Path, required=True)
    parser.add_argument("--mycpu", action="store_true")
    parser.add_argument("--cc", default=os.environ.get("RISCV_CC", "riscv-none-elf-gcc"))
    parser.add_argument("--output", type=Path, default=ROOT / "build/final/fma")
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    edge = (0, 1, 0x8000000000000000, 0x0010000000000000, bits(1), bits(-1),
            0x7fefffffffffffff, 0x7ff0000000000000, 0xfff0000000000000,
            0x7ff0000000000001, 0x7ff8000000000000)
    triples = [(a,b,c) for a in edge for b in edge for c in edge]
    rng = random.Random(0xf64)
    for i in range(10000):
        a,b,c = (rng.getrandbits(64) for _ in range(3))
        if i % 2:
            from test_acc import number
            product = number(a) * number(b)
            c = bits(-product)
        triples.append((a,b,c))
    expected = [oracle([(a,b),(c,bits(1))],0)[0] for a,b,c in triples]
    source = args.output / "fma.c"
    rows = ",\n".join("{"+",".join(f"UINT64_C(0x{x:016x})" for x in t)+"}" for t in triples)
    source.write_text('''#include "xc_acc.h"
#include "xc_math.h"
#include <stdio.h>
#include <inttypes.h>
static const uint64_t triples[][3]={''' + rows + '''};
int main(void) {
    for(unsigned i=0;i<sizeof(triples)/sizeof(triples[0]);++i) {
        const uint64_t *v=triples[i];
        uint64_t result=xc_double_bits(xc_fma(xc_bits_double(v[0]),xc_bits_double(v[1]),xc_bits_double(v[2])));
        if((result & UINT64_C(0x7fffffffffffffff)) > UINT64_C(0x7ff0000000000000))
            result=UINT64_C(0x7ff8000000000000);
        printf("%016" PRIx64 "\\n",result);
    }
    return 0;
}
''')
    program = args.output / "fma.elf"
    command = compile_program(args, [str(source)], [], [args.library.resolve()], program, core=args.mycpu)
    arguments = [str(args.runner.resolve()), str(program)]
    if args.mycpu:
        arguments.append("+max_cycles=10000000000")
    process = subprocess.run(arguments, capture_output=True, text=True, timeout=1200)
    (args.output / "stdout.log").write_text(process.stdout)
    (args.output / "stderr.log").write_text(process.stderr)
    actual = [int(line,16) for line in process.stdout.splitlines() if len(line)==16]
    failures = [(i,hex(a),hex(b)) for i,(a,b) in enumerate(zip(actual,expected)) if a!=b]
    report = dict(passed=not process.returncode and actual==expected, cases=len(expected),
        failures=failures[:20], command=command, runner_sha256=digest(args.runner),
        program_sha256=digest(program), library_sha256=digest(args.library),
        source_sha256=digest(ROOT / "vendor/musl-1.2.5/src/fma.c"),
        generated_source_sha256=digest(source), stderr=process.stderr)
    (args.output / "results.json").write_text(json.dumps(report,indent=2)+"\n")
    if not report["passed"]:
        raise ValueError(report)
    print("FMA_PASS",len(expected),flush=True)


if __name__ == "__main__":
    main()
