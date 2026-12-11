#!/usr/bin/env python3
"""Run eight complete applications on upstream rv32emu + course AXI RTL."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from ecosystem_isa import ISAS, check_isa
import re
import subprocess
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isa", choices=ISAS, default="rv32im")
    args = parser.parse_args()
    build = ROOT / "build/ecosystem/apps"
    build.mkdir(parents=True, exist_ok=True)
    out = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/ecosystem"))
    out.mkdir(exist_ok=True)
    exe = (
        ROOT / "build/ecosystem" / ("xcal-rv32.exe" if os.name == "nt" else "xcal-rv32")
    )
    receipt = json.loads((out / "build.json").read_text())
    assert sha(exe) == receipt["executable_sha256"]
    cc = os.environ.get("RISCV_CC", "riscv-none-elf-gcc")
    math = Path(
        os.environ.get("XCAL_RV_MATH", str(ROOT / "build/libxc_math_rv32.a"))
    ).resolve()
    flags = [
        "-std=c11",
        "-O3",
        "-march=rv32im",
        "-mabi=ilp32",
        "-ffreestanding",
        "-fno-builtin",
        "-fno-stack-protector",
        "-ffunction-sections",
        "-fdata-sections",
        "-ffp-contract=off",
        "-Iinclude",
        "-DXCAL_TARGET=1",
        "-DXCAL_DOT_MMIO=1",
    ]
    subprocess.run(
        [
            cc,
            *flags,
            "-Dxc_dot64=xc_dot64_software_backend",
            "-Dxc_sum64=xc_sum64_software_backend",
            "-c",
            "src/xc_acc.c",
            "-o",
            str(build / "acc.o"),
        ],
        cwd=ROOT,
        check=True,
    )
    reference = json.loads(
        (ROOT / "results/refine/applications_core_verilator.json").read_text()
    )
    reference = {
        r["case"]: r["output_sha256"]
        for r in reference["runs"]
        if r["mode"] == "software"
    }
    rows = []
    archives = []
    for case in range(8):
        elf = build / f"app{case}.elf"
        cmd = [
            cc,
            *flags,
            f"-DBENCH_CASE={case}",
            "examples/start.S",
            "examples/refine_bench.c",
            "src/xc_vector.c",
            "src/xc_sparse.c",
            "src/xc_verify.c",
            "src/xc_acc_mmio.c",
            "src/xc_mmio_backend.c",
            "src/xcalculus.c",
            "src/xcal_ref.c",
            "src/xc_memory.c",
            str(build / "acc.o"),
            str(math),
            "-nostdlib",
            "-Wl,--gc-sections",
            "-T",
            "examples/linker.ld",
            "-lgcc",
            "-o",
            str(elf),
        ]
        subprocess.run(cmd, cwd=ROOT, check=True)
        check_isa(elf, args.isa, cc)
        archives.append(elf)
        for seed in [0, 1, 2, 3] if case in (0, 7) else [0]:
            binary = build / f"app{case}_seed{seed}.bin"
            log = binary.with_suffix(".log")
            env = os.environ.copy()
            env["XCAL_BUS_SEED"] = str(seed)
            start = time.monotonic()
            with binary.open("wb") as f, log.open("wb") as err:
                r = subprocess.run(
                    [str(exe), str(elf)], stdout=f, stderr=err, env=env, timeout=900
                )
            text = log.read_text()
            assert r.returncode == 0, text
            count = re.search(r"XCAL_RV32 exit=0 instructions=(\d+)", text)
            bus = re.search(r"XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)", text)
            assert count and bus and int(bus[2]) > 0 and int(bus[3]) > 0, text
            assert sha(binary) == reference[case], ("full output differs", case, seed)
            rows.append(
                {
                    "case": case,
                    "seed": seed,
                    "passed": True,
                    "output_sha256": sha(binary),
                    "output_bytes": binary.stat().st_size,
                    "elf_sha256": sha(elf),
                    "instructions": int(count[1]),
                    "device_clocks": int(bus[1]),
                    "reads": int(bus[2]),
                    "writes": int(bus[3]),
                    "host_seconds": time.monotonic() - start,
                    "build_command": cmd,
                    "elf": elf.relative_to(ROOT).as_posix(),
                    "output": binary.relative_to(ROOT).as_posix(),
                }
            )
            archives.extend([binary, log])
            print(
                "ECOSYSTEM_APP_PASS",
                case,
                "seed",
                seed,
                "instructions",
                count[1],
                flush=True,
            )
    with zipfile.ZipFile(
        out / "applications.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9
    ) as z:
        z.write(math, "inputs/math.a")
        for path in archives:
            z.write(path, path.relative_to(ROOT).as_posix())
    sources = [
        "tools/ecosystem_isa.py",
        "examples/start.S",
        "examples/refine_bench.c",
        "examples/linker.ld",
        "include/target_io.h",
        "src/xc_acc.c",
        "src/xc_vector.c",
        "src/xc_sparse.c",
        "src/xc_verify.c",
        "src/xc_acc_mmio.c",
        "src/xc_mmio_backend.c",
        "src/xcalculus.c",
        "src/xcal_ref.c",
        "src/xc_memory.c",
        "src/xc_reduction_internal.h",
        "src/xc_sparse_internal.h",
        "tools/test_ecosystem.py",
    ]
    report = {
        "passed": True,
        "isa": args.isa,
        "runs": rows,
        "math_archive_sha256": sha(math),
        "runner_sha256": sha(exe),
        "sources": {p: sha(ROOT / p) for p in sources},
        "archive_sha256": sha(out / "applications.zip"),
        "measurement": "rv32emu instructions and peripheral clocks separately; accumulator identified by build.json; no CPU-clock speedup inferred",
    }
    (out / "applications.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
