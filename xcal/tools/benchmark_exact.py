#!/usr/bin/env python3
"""Compare full-range TwoProduct/xsum and expansion software on the same solver."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import subprocess
import sys
from types import SimpleNamespace

from matrix_reference import solution, exact, bound_checks
from test_calculus_hardware import compile_program, run_target

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_acc import bits, oracle


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def vectors():
    edge = (0, 1, 0x8000000000000000, 0x0010000000000000, bits(1), bits(-1),
            0x7fefffffffffffff, 0x7ff0000000000000, 0x7ff0000000000001, 0x7ff8000000000000)
    rows = [[], [(bits(1), bits(1)), (bits(-1), bits(1))]]
    rows += [[(a, b)] for a in edge for b in edge]
    rng = random.Random(20261213)
    for i in range(500):
        row = []
        for _ in range(rng.randrange(1, 40)):
            if i % 3:
                a, b = bits(rng.uniform(-10, 10)), bits(rng.uniform(-10, 10))
            else:
                ea = rng.randrange(2047)
                eb = min(2046, max(0, 2046 - ea + rng.choice((-971, -970, 970, 971))))
                a = (rng.randrange(2) << 63) | (ea << 52) | rng.getrandbits(52)
                b = (rng.randrange(2) << 63) | (eb << 52) | rng.getrandbits(52)
            row.append((a, b))
        if i % 2:
            row += [(a ^ (1 << 63), b) for a, b in row]
            rng.shuffle(row)
        rows.append(row)
    return rows


def contract_source(path):
    rows = vectors()
    pairs, offsets, expected = [], [0], []
    for row in rows:
        pairs.extend(row)
        offsets.append(len(pairs))
        for sx, sy in ((1, 1), (2, 3), (-1, -2), (0, 1), (1, 0)):
            selected = [(row[i if sx else 0][0], row[i if sy else 0][1]) for i in range(len(row))]
            expected.append(oracle(selected, 0)[0])
    source = '''#include "xc_acc.h"
#include <inttypes.h>
#include <stdio.h>
extern double __wrap_xc_dot64(const double*,ptrdiff_t,const double*,ptrdiff_t,size_t,unsigned*);
static const uint64_t pairs[][2]={PAIRS};
static const unsigned offsets[]={OFFSETS};
static const int strides[][2]={{1,1},{2,3},{-1,-2},{0,1},{1,0}};
static double x[1024],y[1024];
int main(void) {
    for(unsigned row=0;row+1<sizeof(offsets)/sizeof(offsets[0]);++row) {
        unsigned n=offsets[row+1]-offsets[row];
        for(unsigned j=0;j<5;++j) {
            int sx=strides[j][0],sy=strides[j][1];
            for(unsigned k=0;k<1024;++k)x[k]=y[k]=7;
            for(unsigned k=0;k<n;++k) {
                x[512+(int)k*sx]=xc_bits_double(pairs[offsets[row]+(sx?k:0)][0]);
                y[512+(int)k*sy]=xc_bits_double(pairs[offsets[row]+(sy?k:0)][1]);
            }
            printf("%016" PRIx64 "\\n",xc_double_bits(__wrap_xc_dot64(x+512,sx,y+512,sy,n,0)));
        }
    }
    return 0;
}
'''
    source = source.replace("PAIRS", ",\n".join(f"{{UINT64_C(0x{a:016x}),UINT64_C(0x{b:016x})}}" for a,b in pairs))
    path.write_text(source.replace("OFFSETS", ",".join(map(str, offsets))))
    return expected


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--libraries", type=Path, default=ROOT / "build/final")
    parser.add_argument("--models", type=Path, default=ROOT / "build/mycpu/final")
    parser.add_argument("--cc", default=os.environ.get("RISCV_CC", "riscv-none-elf-gcc"))
    parser.add_argument("--output", type=Path, default=ROOT / "build/final/exact-software")
    args = parser.parse_args()
    for key in ("runner", "libraries", "models", "output"):
        setattr(args, key, getattr(args, key).resolve())
    args.output.mkdir(parents=True, exist_ok=True)
    pin = json.loads((ROOT / "benchmarks/xsum/manifest.json").read_text())
    for row in pin["files"]:
        assert digest(ROOT / "benchmarks/xsum" / row["path"]) == row["sha256"]
    report = dict(complete=False, upstream=pin, runner_sha256=digest(args.runner),
                  algorithm="TwoProduct plus unmodified xsum, or FastTwoSum expansions of length 2/4/8 with lazy xsum spill; exact full-range fallback and signed zero preserved.",
                  sources={n:digest(ROOT/n) for n in ("benchmarks/exact_dot.c", "tools/benchmark_exact.py")}, records=[])
    source = args.output / "contract.c"
    expected = contract_source(source)
    env = os.environ.copy()
    if os.name == "nt":
        env["PATH"] = "C:/msys64/usr/bin;" + env["PATH"]
    matrix = ROOT / "build/sparse/1138_bus.xcsr"
    def execute(program, arguments, name):
        process = subprocess.run([str(args.runner), str(program), *map(str, arguments)],
                                 cwd=ROOT, env=env, capture_output=True, text=True, timeout=3600)
        (args.output / (name + ".out")).write_text(process.stdout)
        (args.output / (name + ".log")).write_text(process.stderr)
        counter = re.search(r"XCAL_RV32 exit=0 instructions=(\d+)", process.stderr)
        if process.returncode or not counter:
            raise RuntimeError(process.stderr)
        return process.stdout, int(counter[1])
    for length in (0, 2, 4, 8):
        flags = [f"-DEXPANSION={length}", "-Ibenchmarks/xsum", "-Wl,--wrap=xc_dot64"]
        sources = ["benchmarks/exact_dot.c", "benchmarks/xsum/xsum.c"]
        library = args.libraries / "library-rv32emu-software/libxcal.a"
        contract = args.output / f"contract-{length}.elf"
        compile_program(args, [str(source), *sources], flags, [library], contract)
        output, _ = execute(contract, [], f"contract-{length}")
        actual = [int(line, 16) for line in output.splitlines()]
        if actual != expected:
            raise ValueError((length, "exact reduction contract failed",
                              [(i,hex(a),hex(b)) for i,(a,b) in enumerate(zip(actual,expected)) if a!=b][:5]))
        program = args.output / f"solve-{length}.elf"
        command = compile_program(args, ["examples/xcal_tool.c", "examples/calculus_command.c", *sources],
                                  flags, [library], program)
        vector = args.output / f"solution-{length}.mtx"
        output, instructions = execute(program, ["solve", matrix, vector, "ic0", "1e-8"], f"solve-{length}")
        result = json.loads(output)
        _, residual, backward = exact(matrix.read_bytes(), solution(vector.read_bytes()))
        bound_checks(result, residual, backward)
        if not result["certificate_passed"]:
            raise ValueError("Solution certificate failed")
        report["records"].append(dict(expansion=length, command=command, elf_sha256=digest(program),
            contract_cases=len(expected), contract_elf_sha256=digest(contract),
            instructions=instructions, result=result, all_row_rational_checks=True,
            solution_sha256=digest(vector), output_sha256=digest(args.output/f"solve-{length}.out")))
        (args.output / "results.json").write_text(json.dumps(report, indent=2)+"\n")
        print("EXACT_SOFTWARE", length, len(expected), instructions, flush=True)
    best = min(report["records"], key=lambda r:r["instructions"])
    length = best["expansion"]
    program = args.output / "best-t4.elf"
    flags = [f"-DEXPANSION={length}", "-Ibenchmarks/xsum", "-Wl,--wrap=xc_dot64"]
    compile_program(args, ["examples/xcal_tool.c", "examples/calculus_command.c",
                          "benchmarks/exact_dot.c", "benchmarks/xsum/xsum.c"], flags,
                    [args.libraries / "library-software/libxcal.a"], program, core=True)
    native = SimpleNamespace(models=args.models, output=args.output, max_cycles=1000000000000, timeout=14400)
    vector = args.output / "best-t4.mtx"
    record, output = run_target(native, "software", program, ["solve", str(matrix), str(vector), "ic0", "1e-8"], "best-t4")
    if vector.read_bytes() != (args.output / f"solution-{length}.mtx").read_bytes():
        raise ValueError("T4 and ISS solutions differ")
    report.update(complete=True, selected_expansion=length, t4=record)
    (args.output / "results.json").write_text(json.dumps(report, indent=2)+"\n")


if __name__ == "__main__":
    main()
