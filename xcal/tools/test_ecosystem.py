#!/usr/bin/env python3
"""Run eight complete applications on upstream rv32emu + course AXI RTL."""
import argparse
import hashlib
import json
import os
from pathlib import Path
from ecosystem_isa import ISAS, check_isa, library_directory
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
    parser.add_argument("--runner", type=Path,
                        default=ROOT / "build/ecosystem" / ("xcal-rv32.exe" if os.name == "nt" else "xcal-rv32"))
    parser.add_argument("--library", type=Path)
    parser.add_argument("--build", type=Path, default=ROOT / "build/ecosystem/apps")
    args = parser.parse_args()
    build = args.build.resolve()
    build.mkdir(parents=True, exist_ok=True)
    out = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    out.mkdir(exist_ok=True)
    exe = args.runner.resolve()
    receipt = json.loads((out / "build.json").read_text())
    assert sha(exe) == receipt["executable_sha256"]
    cc = os.environ.get("RISCV_CC", "riscv-none-elf-gcc")
    library = (args.library or library_directory(ROOT, args.isa, "mmio") / "libxcal.a").resolve()
    flags = [
        "-std=c11",
        "-O3",
        "-march=" + args.isa,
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
    reference = json.loads((ROOT / "data/reference/binary64_applications.json").read_text())
    reference = {
        r["case"]: r["output_sha256"] for r in reference["runs"] if r["mode"] == "software"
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
            str(library),
            "-nostartfiles",
            "-Wl,--gc-sections",
            "-T",
            "examples/linker.ld",
            "-lm",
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
                r = subprocess.run([str(exe), str(elf)], stdout=f, stderr=err, env=env, timeout=900)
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
    with zipfile.ZipFile(out / "applications.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        z.write(library, "inputs/libxcal.a")
        for path in archives:
            z.write(path, path.relative_to(ROOT).as_posix())
    sources = [
        "tools/ecosystem_isa.py",
        "examples/start.S",
        "examples/refine_bench.c",
        "examples/linker.ld",
        "include/target_io.h",
        "src/reduction/xc_acc.c",
        "src/binary64/xc_vector.c",
        "src/linalg/xc_sparse.c",
        "src/linalg/xc_verify.c",
        "src/reduction/xc_acc_mmio.c",
        "src/reduction/xc_mmio_backend.c",
        "src/binary64/xcalculus.c",
        "src/internal/xc_reduction_internal.h",
        "src/internal/xc_sparse_internal.h",
        "tools/test_ecosystem.py",
    ]
    report = {
        "passed": True,
        "isa": args.isa,
        "runs": rows,
        "library_sha256": sha(library),
        "runner_sha256": sha(exe),
        "sources": {p: sha(ROOT / p) for p in sources},
        "archive_sha256": sha(out / "applications.zip"),
        "measurement": "rv32emu instructions and peripheral clocks separately; accumulator identified by build.json; no CPU-clock speedup inferred",
    }
    (out / "applications.json").write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
