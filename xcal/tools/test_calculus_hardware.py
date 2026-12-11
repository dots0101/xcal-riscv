#!/usr/bin/env python3
"""Replay native calculus and exact integer products on the existing XACC RTL.

The MMIO multiplier check uses official rv32emu plus the actual AXI peripheral.
The end-to-end cases use the complete clocked V13 CPU, counting CPU cycles.
No host arithmetic callback supplies an answer to either target.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_core_receipt(receipt):
    published = json.loads((ROOT / "results/review/v13/v13_build.json").read_text())
    if receipt["variant"] != "v13" or set(receipt["sources"]) != set(published["sources"]):
        raise ValueError("CPU receipt has a different hardware source set")
    for name, expected in published["sources"].items():
        if receipt["sources"][name] == expected:
            continue
        # Generated text may have platform-specific line endings. Preserve
        # both byte identities and compare only that permitted difference.
        if name != "build/v5/v13/rv32_xcal_core.sv":
            raise ValueError("CPU source changed: " + name)
        text = receipt.get("source_overrides", {}).get(name)
        if text is None:
            text = (ROOT / name).read_bytes().decode("utf-8")
            receipt.setdefault("source_overrides", {})[name] = text
        raw = text.encode("utf-8")
        if hashlib.sha256(raw).hexdigest() != receipt["sources"][name]:
            raise ValueError("Generated CPU source differs from its build receipt")
        with zipfile.ZipFile(ROOT / "results/review/sources.zip") as archive:
            original = archive.read("sources/" + expected + "/" + name)
        if raw.replace(b"\r\n", b"\n") != original.replace(b"\r\n", b"\n"):
            raise ValueError("Generated CPU logic differs from the published V13")
    return receipt


def prepare_frozen_cpu():
    """Recover generated HDL inputs without rebuilding historical applications."""
    receipt = json.loads((ROOT / "results/optimized/signfill_build.json").read_text())
    with zipfile.ZipFile(ROOT / "results/optimized/artifacts.zip") as archive:
        for name, expected in receipt["sources"].items():
            target = ROOT / name
            if target.is_file() and digest(target) == expected:
                continue
            if not name.startswith("build/") or not target.resolve().is_relative_to(
                (ROOT / "build").resolve()
            ):
                raise ValueError("Pinned CPU source changed: " + name)
            raw = archive.read(name)
            if hashlib.sha256(raw).hexdigest() != expected:
                raise ValueError("Invalid generated CPU source archive")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)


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
    return expected


def compile_program(args, source, flags, libraries, program, core=False):
    startup = "examples/start.S" if core else "integrations/rv32emu/start.S"
    linker = "examples/linker.ld" if core else "integrations/rv32emu/linker.ld"
    command = [
        args.cc,
        "-O3",
        "-std=c11",
        "-march=rv32im",
        "-mabi=ilp32",
        "-ffunction-sections",
        "-fdata-sections",
        "-fno-fast-math",
        "-ffp-contract=off",
        "-Iinclude",
        "-Isrc",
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
    if core:
        command.insert(1, "-Wl,--defsym=_end=__heap_start")
    process = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
    program.with_suffix(".build.log").write_text(process.stdout + process.stderr)
    if process.returncode:
        raise RuntimeError(process.stdout + process.stderr)
    return command


def multipliers(args):
    if args.runner is None:
        raise ValueError("multipliers require --runner")
    out = args.output / "multipliers"
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for pattern in range(4):
        program = out / f"pattern{pattern}.elf"
        command = compile_program(
            args,
            ["tests/mp_acc_kernel.c", "src/xc_mp_acc.c", "src/xc_acc_mmio.c"],
            ["-DXCAL_MP_ACC_MIN_WORDS=1", "-DXCAL_MP_ACC_MMIO=1", f"-DXC_KERNEL_PATTERN={pattern}"],
            [],
            program,
        )
        started = time.monotonic()
        process = subprocess.run(
            [str(args.runner.resolve()), str(program)], capture_output=True, timeout=1800
        )
        program.with_suffix(".out").write_bytes(process.stdout)
        program.with_suffix(".log").write_bytes(process.stderr)
        if process.returncode or process.stdout != products(pattern):
            raise ValueError(
                (pattern, process.returncode, "integer product mismatch", process.stderr)
            )
        rows.append(
            dict(
                pattern=pattern,
                shapes=4225,
                passed=True,
                seconds=time.monotonic() - started,
                output_sha256=hashlib.sha256(process.stdout).hexdigest(),
                elf_sha256=digest(program),
                runner_sha256=digest(args.runner),
                command=command,
            )
        )
        (out / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
        print("AXI_INTEGER_PRODUCTS_PASS", pattern, 4225, flush=True)


def core_cases(args):
    from test_core import elf_to_hex

    if args.core is None:
        raise ValueError("core cases require --core")
    receipt = verify_core_receipt(json.loads(args.core_receipt.read_text()))
    if digest(args.core) != receipt["executable_sha256"]:
        raise ValueError("CPU simulator differs from the published V13 build receipt")
    out = args.output / "core"
    out.mkdir(parents=True, exist_ok=True)
    (out / "simulator_build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    rows = []
    for case in map(int, args.cases.split(",")):
        outputs = []
        for backend in ("software", "custom1"):
            program = out / f"case{case}_{backend}.elf"
            library = args.library_root / f"library-rv32im-{backend}/libxcal.a"
            sources = (
                ["examples/heat_pipeline.c"]
                if case == 4
                else ["tests/calculus_core.c", "examples/calculus_command.c"]
            )
            defines = ["-DXC_HEAT_CORE"] if case == 4 else [f"-DXC_CORE_CASE={case}"]
            build_command = compile_program(
                args, sources, defines, [library.resolve()], program, core=True
            )
            image, output = program.with_suffix(".hex"), program.with_suffix(".out")
            metadata = elf_to_hex(program, image)
            command = [
                str(args.core.resolve()),
                f"+image={image}",
                f"+output={output}",
                "+max_cycles=4000000000",
                "+memory_wait=0",
            ]
            started = time.monotonic()
            process = subprocess.run(command, capture_output=True, text=True, timeout=1800)
            program.with_suffix(".log").write_text(process.stdout + process.stderr)
            match = re.search(r"CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)", process.stdout)
            if process.returncode or match is None:
                raise ValueError(
                    (case, backend, process.returncode, process.stdout, process.stderr)
                )
            outputs.append(output.read_bytes())
            rows.append(
                dict(
                    case=case,
                    backend=backend,
                    cycles=int(match[1]),
                    instructions=int(match[2]),
                    seconds=time.monotonic() - started,
                    result=json.loads(outputs[-1]),
                    metadata=metadata,
                    library_sha256=digest(library),
                    simulator_sha256=digest(args.core),
                    build_command=build_command,
                    command=command,
                )
            )
            (out / "results.json").write_text(json.dumps(rows, indent=2) + "\n")
            print("CALCULUS_FULL_CPU_PASS", case, backend, rows[-1]["cycles"], flush=True)
        if outputs[0] != outputs[1]:
            raise ValueError((case, "software and hardware output differ"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build-core", "multipliers", "core", "all"))
    parser.add_argument("--cc", default=os.environ.get("RISCV_CC", "riscv-none-elf-gcc"))
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--core", type=Path)
    parser.add_argument(
        "--core-receipt",
        type=Path,
        default=ROOT / "results/review/v13/v13_build.json",
        help="Build receipt for this simulator; fresh builds may have a different executable hash",
    )
    parser.add_argument("--cases", default="0,1,2,3,4")
    parser.add_argument("--library-root", type=Path, default=ROOT / "build")
    parser.add_argument("--output", type=Path, default=ROOT / "build/calculus-hardware")
    args = parser.parse_args()
    if args.stage == "build-core":
        prepare_frozen_cpu()
        subprocess.run(
            [sys.executable, str(ROOT / "tools/evaluate_v5.py"), "--variant", "v13", "build"],
            check=True,
        )
        return
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    sources = [
        "tests/mp_acc_kernel.c",
        "tests/calculus_core.c",
        "src/xc_mp_acc.c",
        "src/xc_acc_mmio.c",
        "examples/calculus_command.c",
        "examples/heat_pipeline.c",
        "examples/start.S",
        "examples/linker.ld",
        "integrations/rv32emu/start.S",
        "integrations/rv32emu/linker.ld",
        "integrations/rv32emu/syscalls.c",
    ]
    sources += ["CMakeLists.txt"]
    sources += [
        p.relative_to(ROOT).as_posix()
        for directory in ("src", "include", "vendor/libbf-2025-06-03")
        for p in sorted((ROOT / directory).glob("*"))
        if p.suffix in (".c", ".h")
    ]
    (args.output / "build.json").write_text(
        json.dumps(
            dict(
                sources={p: digest(ROOT / p) for p in sources},
                compiler=subprocess.check_output([args.cc, "--version"], text=True).splitlines()[0],
            ),
            indent=2,
        )
        + "\n"
    )
    if args.stage in ("multipliers", "all"):
        multipliers(args)
    if args.stage in ("core", "all"):
        core_cases(args)


if __name__ == "__main__":
    main()
