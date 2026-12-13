#!/usr/bin/env python3
"""Exercise the installed adaptive API and both standard-RV32 fallback paths."""
import argparse
import json
import os
from pathlib import Path
from ecosystem_isa import ISAS, library_directory, check_isa
import re
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha(path):
    import hashlib

    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isa", choices=ISAS, default="rv32im")
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--software-library", type=Path)
    parser.add_argument("--mmio-library", type=Path)
    args = parser.parse_args()
    runner = args.runner.resolve()
    build = ROOT / ("build/review/adaptive_" + args.isa)
    build.mkdir(parents=True, exist_ok=True)
    runs, files, calculus_clients = [], [], []
    for backend in ("software", "mmio"):
        supplied = args.software_library if backend == "software" else args.mmio_library
        library = supplied.resolve() if supplied else library_directory(ROOT, args.isa, backend)
        if not supplied:
            subprocess.run(
                [
                    "cmake",
                    "-S",
                    str(ROOT),
                    "-B",
                    str(library),
                    "-G",
                    "Ninja",
                    "-DCMAKE_BUILD_TYPE=Release",
                    "-DCMAKE_TOOLCHAIN_FILE=" + str(ROOT / "cmake/rv32.cmake"),
                    "-DXCAL_BACKEND=" + backend,
                    "-DXCAL_RISCV_ARCH=" + args.isa,
                ],
                check=True,
            )
            subprocess.run(["cmake", "--build", str(library), "--parallel", "4"], check=True)
        elf = build / (backend + ".elf")
        command = [
            os.environ.get("RISCV_CC", "riscv-none-elf-gcc"),
            "-std=c11",
            "-O3",
            "-march=" + args.isa,
            "-mabi=ilp32",
            "-ffp-contract=off",
            "-fno-fast-math",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Iinclude",
            "-nostartfiles",
            "-Wl,--gc-sections",
            "-T",
            "integrations/rv32emu/linker.ld",
            "integrations/rv32emu/start.S",
            "integrations/rv32emu/syscalls.c",
            "tests/test_adaptive_contract.c",
            str(library / "libxcal.a"),
            "-lm",
            "-o",
            str(elf),
        ]
        subprocess.run(command, cwd=ROOT, check=True)
        result = subprocess.run([str(runner), str(elf)], capture_output=True, check=True)
        log = build / (backend + ".log")
        log.write_bytes(result.stdout + result.stderr)
        bus = re.search(rb"clocks=(\d+) reads=(\d+) writes=(\d+)", result.stderr)
        assert bus
        clocks, reads, writes = map(int, bus.groups())
        assert (reads > 0 and writes > 0) if backend == "mmio" else (reads == writes == 0)
        disassembly = subprocess.check_output(
            [
                str(
                    Path(command[0]).with_name(
                        "riscv-none-elf-objdump.exe"
                        if os.name == "nt"
                        else "riscv-none-elf-objdump"
                    )
                ),
                "-d",
                str(elf),
            ]
        )
        check_isa(elf, args.isa, command[0])
        assert (b"fmadd.d" in disassembly) == (
            args.isa == "rv32imfd"
        ), "Wrong FMA implementation for target ISA"
        asm = build / (backend + ".asm")
        asm.write_bytes(disassembly)
        runs.append(
            {
                "backend": backend,
                "passed": True,
                "elf_sha256": sha(elf),
                "fmadd_d_present": args.isa == "rv32imfd",
                "device_clocks": clocks,
                "reads": reads,
                "writes": writes,
                "build_command": command,
            }
        )
        files += [elf, log, asm]
        # The second consumer uses only installed public numerical APIs:
        # improper integration, endpoint singularities, Cauchy PV, AD and GEMM.
        calculus_elf = build / (backend + "_calculus.elf")
        calculus_command = [
            (
                "examples/calculus_client.c"
                if v == "tests/test_adaptive_contract.c"
                else str(calculus_elf) if v == str(elf) else v
            )
            for v in command
        ]
        subprocess.run(calculus_command, cwd=ROOT, check=True)
        calculus = subprocess.run([str(runner), str(calculus_elf)], capture_output=True, check=True)
        calculus_log = build / (backend + "_calculus.log")
        calculus_log.write_bytes(calculus.stdout + calculus.stderr)
        bus = re.search(rb"clocks=(\d+) reads=(\d+) writes=(\d+)", calculus.stderr)
        need_bus = tuple(map(int, bus.groups()))
        assert (
            (need_bus[1] > 0 and need_bus[2] > 0) if backend == "mmio" else need_bus[1:] == (0, 0)
        )
        calculus_clients.append(
            {
                "backend": backend,
                "passed": True,
                "command": calculus_command,
                "elf_sha256": sha(calculus_elf),
                "stdout": calculus.stdout.decode(),
                "device_clocks": need_bus[0],
                "reads": need_bus[1],
                "writes": need_bus[2],
            }
        )
        files += [calculus_elf, calculus_log]
    out = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    archive = out / "adaptive_target.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as z:
        for p in files:
            z.write(p, p.relative_to(ROOT).as_posix())
    sources = [
        "tools/ecosystem_isa.py",
        "src/linalg/xc_verify_adaptive.c",
        "include/xc_verify_adaptive.h",
        "src/linalg/xc_verify.c",
        "src/reduction/xc_acc.c",
        "src/binary64/xc_vector.c",
        "src/binary64/xcalculus.c",
        "examples/calculus_client.c",
        "tests/test_adaptive_contract.c",
        "tools/test_adaptive_target.py",
        "CMakeLists.txt",
    ]
    report = {
        "passed": True,
        "isa": args.isa,
        "runs": runs,
        "calculus_clients": calculus_clients,
        "runner_sha256": sha(runner),
        "sources": {p: sha(ROOT / p) for p in sources},
        "archive_sha256": sha(archive),
        "artifacts": {p.relative_to(ROOT).as_posix(): sha(p) for p in files},
    }
    (out / "adaptive_target.json").write_text(json.dumps(report, indent=2) + "\n")
    print("ADAPTIVE_TARGET_CONTRACTS_PASS", [(r["backend"], r["reads"], r["writes"]) for r in runs])


if __name__ == "__main__":
    main()
