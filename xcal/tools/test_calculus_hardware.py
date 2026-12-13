#!/usr/bin/env python3
"""Execute complete Xcal programs on matched MyCPU T4 configurations."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time
from build_cpu import digest, verify_core_receipt

ROOT = Path(__file__).resolve().parents[1]


def products(pattern):
    state = 0x73A97B21
    expected = bytearray()
    for n in range(1, 66):
        for m in range(1, 66):
            operands = []
            for count in (n, m):
                words = []
                for i in range(count):
                    state ^= (state << 13) & 0xFFFFFFFF
                    state ^= state >> 17
                    state ^= (state << 5) & 0xFFFFFFFF
                    value = (
                        state
                        if pattern == 0
                        else (
                            0xFFFFFFFF
                            if pattern == 1
                            else 0 if pattern == 2 or i % 3 else 1 << (state % 32)
                        )
                    )
                    words.append(value)
                operands.append(sum(value << (32 * i) for i, value in enumerate(words)))
            expected.extend((operands[0] * operands[1]).to_bytes(4 * (n + m), "little"))
            if n == m:
                expected.extend((operands[0] ** 2).to_bytes(8 * n, "little"))
    return expected


def compile_program(args, source, flags, libraries, program, core=False):
    startup = "integrations/mycpu/start.S" if core else "integrations/rv32emu/start.S"
    linker = "integrations/mycpu/linker.ld" if core else "integrations/rv32emu/linker.ld"
    command = [
        args.cc,
        "-O3",
        "-std=c11",
        "-march=rv32im_zicsr" if core else "-march=rv32im",
        "-mabi=ilp32",
        "-ffunction-sections",
        "-fdata-sections",
        "-fno-fast-math",
        "-ffp-contract=off",
        "-Iinclude",
        "-Isrc/internal",
        "-Iexamples",
        "-Ivendor/libbf-2025-06-03",
        *flags,
        *source,
        startup,
        "integrations/rv32emu/syscalls.c",
        *map(str, libraries),
        "-nostartfiles",
        "-Wl,--gc-sections",
        "-T" + linker,
        "-lm",
        "-o",
        str(program),
    ]
    process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    program.with_suffix(".build.log").write_text(process.stdout + process.stderr)
    if process.returncode:
        raise RuntimeError(process.stdout + process.stderr)
    return command


def run_target(args, configuration, program, arguments, name, wait=0):
    model = args.models / configuration
    executable = model / ("core.exe" if os.name == "nt" else "core")
    receipt = verify_core_receipt(json.loads((model / "build.json").read_text()))
    if digest(executable) != receipt["executable_sha256"]:
        raise ValueError("Simulator differs from its build receipt")
    output = args.output / (name + ".out")
    command = [str(executable), str(program), f"+output={output}",
               f"+max_cycles={args.max_cycles}", f"+memory_wait={wait}", *arguments]
    started = time.monotonic()
    process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, timeout=args.timeout)
    (args.output / (name + ".log")).write_text(process.stdout + process.stderr)
    match = re.search(r"CORE_RESULT exit=0 (.*)", process.stdout)
    if process.returncode or not match:
        raise RuntimeError(name + ": " + process.stdout + process.stderr)
    row = dict(name=name, configuration=configuration, arguments=arguments, memory_wait=wait,
               seconds=time.monotonic() - started, command=command,
               counters={k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", match[1])},
               elf_sha256=digest(program), output_sha256=digest(output),
               simulator_sha256=digest(executable), rtl_sha256=receipt["rtl_sha256"])
    print("MYCPU_PASS", name, row["counters"]["cycles"], flush=True)
    return row, output.read_bytes()


def multipliers(args):
    rows = []
    for pattern in range(4):
        program = args.output / f"products-{pattern}.elf"
        compile_program(args, ["tests/mp_acc_kernel.c", "src/reduction/xc_mp_acc.c"],
                        ["-DXCAL_MP_ACC_MIN_WORDS=1", "-DXCAL_DOT_NATIVE=1",
                         f"-DXC_KERNEL_PATTERN={pattern}"], [], program, core=True)
        row, output = run_target(args, "xacc", program, [], f"products-{pattern}")
        if output != products(pattern):
            raise ValueError((pattern, "integer oracle mismatch"))
        row.update(pattern=pattern, shapes=4290)
        rows.append(row)
        save(args, "products", rows)


def context(args):
    program = args.output / "context.elf"
    compile_program(args, ["tests/mycpu_xacc.c"], ["-DXCAL_DOT_NATIVE=1"], [], program, core=True)
    rows = []
    for latency in (0, 1, 5):
        row, output = run_target(args, "xacc", program, [], f"context-{latency}", latency)
        if b"interrupts=64 illegal=64 failed=0" not in output:
            raise ValueError(output)
        rows.append(row)
    save(args, "context", rows)


CASES = [
    ("polynomial", ["integrate", "x*x", "0", "1", "128", "--both"]),
    ("evaluation", ["eval", "exp(sin(x))+sqrt(1+x*x)", "0.125", "512", "--both"]),
    ("derivative", ["differentiate", "exp(sin(x))", "0.125", "256", "4", "--both"]),
    ("root", ["root", "x^3-2", "1", "2", "1024", "--both"]),
    ("gaussian", ["integrate", "exp(-x*x)", "0", "1", "512", "--both"]),
    ("quadratic", ["integrate", "3/(2*x*x+3*x+7)", "-2", "1", "512", "--both"]),
    ("hyperbolic", ["integrate", "sech(3*x+1)^6", "-0.25", "1", "512", "--both"]),
    ("principal-value", ["pv", "exp(x)", "-1", "1", "0", "256", "--both"]),
    ("infinite", ["integrate", "1/(1+x*x)", "0", "inf", "256", "--both"]),
    ("weighted", ["integrate-weighted", "exp(x)", "-1", "2", "-1", "2", "128", "--both"]),
    ("pv-infinity", ["pv-infinity", "x/(1+x*x)", "128", "--absolute"]),
    ("heat", ["3", "exp(-x*x)"]),
]


def core_cases(args):
    rows = []
    programs = {}
    for backend, configuration in (("software", "software"), ("custom1", "xacc")):
        library = args.library_root / f"library-{backend}/libxcal.a"
        for kind, sources in (("cli", ["examples/xcal_tool.c", "examples/calculus_command.c"]),
                              ("heat", ["examples/heat_pipeline.c"])):
            elf = args.output / f"{kind}-{backend}.elf"
            compile_program(args, sources, [], [library], elf, core=True)
            programs[configuration, kind] = elf
    for name, arguments in CASES:
        if args.cases and name not in args.cases.split(","):
            continue
        outputs = []
        for configuration in ("software", "xacc"):
            elf = programs[configuration, "heat" if name == "heat" else "cli"]
            row, data = run_target(args, configuration, elf, arguments, name + "-" + configuration)
            row["result"] = json.loads(data)
            outputs.append(data)
            rows.append(row)
            save(args, "core", rows)
        if outputs[0] != outputs[1]:
            raise ValueError(name + ": software and hardware outputs differ")


def dispatch_cases(args):
    rows = []
    for pattern in (0, 1):
        for words in map(int, args.words.split(",")):
            for square in (0, 1):
                outputs = []
                for hardware, configuration in ((0, "software"), (1, "xacc")):
                    name = f"p{pattern}-n{words}-s{square}-h{hardware}"
                    program = args.output / (name + ".elf")
                    flags = [f"-DXC_KERNEL_WORDS={words}", f"-DXC_KERNEL_SQUARE={square}",
                             f"-DXC_KERNEL_METHOD={hardware}", f"-DXC_KERNEL_PATTERN={pattern}",
                             "-DXCAL_MP_ACC_MIN_WORDS=1", "-DXCAL_DOT_NATIVE=1"]
                    compile_program(args, ["tests/mp_acc_kernel.c", "src/reduction/xc_mp_acc.c"],
                                    flags, [], program, core=True)
                    row, output = run_target(args, configuration, program, [], name)
                    row.update(pattern=pattern, words=words, square=square, hardware=hardware)
                    rows.append(row)
                    outputs.append(output)
                if outputs[0] != outputs[1]:
                    raise ValueError(name + ": product mismatch")
                save(args, "dispatch", rows)


def sparse_cases(args):
    from matrix_reference import solution, exact, bound_checks
    rows = []
    programs = {}
    for backend, configuration in (("software", "software"), ("custom1", "xacc")):
        library = args.library_root / f"library-{backend}/libxcal.a"
        elf = args.output / f"sparse-{backend}.elf"
        compile_program(args, ["examples/xcal_tool.c", "examples/calculus_command.c"],
                        [], [library], elf, core=True)
        programs[configuration] = elf
    for name in args.matrices.split(','):
        matrix = ROOT / "build/sparse" / (name + ".xcsr")
        outputs = []
        for configuration in ("software", "xacc"):
            vector = args.output / f"{name}-{configuration}.mtx"
            method = "jacobi" if name == "bcsstk18" else "ic0"
            arguments = ["solve", str(matrix), str(vector), method, "1e-8"]
            row, data = run_target(args, configuration, programs[configuration], arguments,
                                   f"{name}-{configuration}")
            report = json.loads(data)
            values = solution(vector.read_bytes())
            _, residual, backward = exact(matrix.read_bytes(), values)
            bound_checks(report, residual, backward)
            if not report['certificate_passed']:
                raise ValueError((name, configuration, 'certificate failed'))
            row.update(result=report, all_row_rational_checks=True, input_sha256=digest(matrix),
                       solution_sha256=digest(vector))
            outputs.append((data, vector.read_bytes()))
            rows.append(row)
            save(args, "sparse", rows)
        if outputs[0] != outputs[1]:
            raise ValueError(name + ': complete solver outputs differ')


def save(args, name, rows):
    (args.output / (name + ".json")).write_text(json.dumps(rows, indent=2) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("multipliers", "context", "core", "dispatch", "sparse", "all"))
    parser.add_argument("--cc", default=os.environ.get("RISCV_CC", "riscv-none-elf-gcc"))
    parser.add_argument("--models", type=Path, default=ROOT / "build/mycpu/final")
    parser.add_argument("--library-root", type=Path, default=ROOT / "build/release")
    parser.add_argument("--output", type=Path, default=ROOT / "build/mycpu/tests")
    parser.add_argument("--cases", default="", help="comma-separated case names, default all")
    parser.add_argument("--words", default="1,2,3,4,6,7,8,9,10,11,12,13,15,16,20,24,32,48,65")
    parser.add_argument("--max-cycles", type=int, default=100000000000)
    parser.add_argument("--timeout", type=int, default=14400)
    parser.add_argument("--matrices", default="1138_bus,thermal1,bcsstk18,G2_circuit")
    args = parser.parse_args()
    for name in ("models", "library_root", "output"):
        setattr(args, name, getattr(args, name).resolve())
    args.output.mkdir(parents=True, exist_ok=True)
    for name, action in (("context", context), ("multipliers", multipliers),
                         ("dispatch", dispatch_cases), ("core", core_cases), ("sparse", sparse_cases)):
        if args.stage in (name, "all"):
            action(args)


if __name__ == "__main__":
    main()
