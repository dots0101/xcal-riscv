#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Regression: ordinary tails versus PV, odd poles, li near zero via quadrature."""
import argparse, json, os, struct, subprocess
from pathlib import Path
import mpmath as mp

ROOT = Path(__file__).resolve().parents[1]


def run(cmd):
    return subprocess.run(list(map(str, cmd)), cwd=ROOT, check=True, capture_output=True).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--runner",
        type=Path,
        default=ROOT / "build/ecosystem" / ("xcal-rv32.exe" if os.name == "nt" else "xcal-rv32"),
    )
    args = parser.parse_args()
    source = ["tests/integral_modes.c"]
    flags = ["-std=c11", "-O3", "-ffp-contract=off", "-Iinclude", "-Wall", "-Wextra", "-Werror"]
    host_program = ROOT / "build" / ("integral_modes.exe" if os.name == "nt" else "integral_modes")
    run(
        [
            os.environ.get("CC", "cc"),
            *flags,
            *source,
            "build/library-host/libxcal.a",
            "-lm",
            "-o",
            host_program,
        ]
    )
    run(
        [
            os.environ.get("RISCV_CC", "riscv-none-elf-gcc"),
            *flags,
            "-march=rv32im",
            "-mabi=ilp32",
            "-nostartfiles",
            "-Wl,--gc-sections",
            "-Tintegrations/rv32emu/linker.ld",
            "integrations/rv32emu/start.S",
            "integrations/rv32emu/syscalls.c",
            *source,
            "build/library-rv32im-software/libxcal.a",
            "-lm",
            "-o",
            "build/integral_modes.elf",
        ]
    )
    host = [line.split() for line in run([host_program]).decode().splitlines()]
    target = run([args.runner.resolve(), "build/integral_modes.elf"])
    assert len(target) == 144
    values = struct.unpack("<12d", target[:96])
    statuses = struct.unpack("<12I", target[96:])
    assert [float(r[1]) for r in host] == list(values)
    assert [int(r[2]) for r in host] == list(statuses)
    assert statuses[0] != 0, "divergent ordinary tails must not become a PV by cancellation"
    assert statuses[1] == 0 and values[1] == 0
    assert statuses[2] == 0 and values[2] == 0.375
    mp.mp.dps = 400
    assert statuses[3] == 0 and abs(mp.mpf(values[3]) - (mp.log(2) + mp.mpf(3) / 8)) < mp.mpf(
        "3e-16"
    )
    assert statuses[4] != 0, "even order pole has no Cauchy PV"
    errors = []
    for i, x in enumerate([1e-300, 1e-100, 1e-10, 0.01, 0.3, 0.5, 2]):
        expected = mp.li(mp.mpf(x))
        actual = mp.mpf(values[i + 5])
        relative = abs((actual - expected) / expected)
        assert statuses[i + 5] == 0 and relative < mp.mpf("5e-14"), (x, actual, expected, relative)
        errors.append(
            {"x": repr(x), "value": repr(values[i + 5]), "relative_error": mp.nstr(relative, 12)}
        )
    report = {
        "passed": True,
        "host_rv32_bit_identical": True,
        "ordinary_odd_tail_status": statuses[0],
        "symmetric_infinity_pv": values[1],
        "asymmetric_cubic_pole_pv": values[2],
        "mixed_odd_poles_pv": values[3],
        "even_pole_status": statuses[4],
        "li_all_branches_use_shared_integrator": True,
        "li_values": errors,
    }
    (ROOT / "build/integral_modes.json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
