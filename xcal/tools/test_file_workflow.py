#!/usr/bin/env python3
"""Check public CLI files, certified bounds, RV32 execution and bad answers."""
import argparse, hashlib, json, math, os, re, struct, subprocess, time, zipfile
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F
from pathlib import Path
from ecosystem_isa import ISAS, library_directory, check_isa
from matrix_reference import binary64 as binary, solution, exact

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/ecosystem/files"


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def values(p):
    return solution(Path(p).read_bytes())


def exact_bounds(p, x):
    _, residual, backward = exact(p.read_bytes(), x)
    return residual, backward


def main():
    global BUILD
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isa", choices=ISAS, default="rv32im")
    parser.add_argument("--host", type=Path)
    parser.add_argument("--software", type=Path)
    parser.add_argument("--mmio", type=Path)
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--build", type=Path, default=BUILD)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    BUILD = args.build.resolve()
    BUILD.mkdir(parents=True, exist_ok=True)
    out = args.output or Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    files = []
    suffix = ".exe" if os.name == "nt" else ""
    host = (args.host or ROOT / "build/library-host" / ("xcal" + suffix)).resolve()
    runner = (args.runner or ROOT / "build/ecosystem" / ("xcal-rv32" + suffix)).resolve()
    programs = {mode: (getattr(args, mode) or library_directory(ROOT, args.isa, mode) / "xcal.elf").resolve()
                for mode in ("software", "mmio")}
    targets = {
        "host": [str(host)],
        **{
            mode: [
                str(runner),
                str(programs[mode]),
            ]
            for mode in ("software", "mmio")
        },
    }
    isa_attributes = {
        mode: check_isa(
            programs[mode],
            args.isa,
            os.environ.get("RISCV_CC", "riscv-none-elf-gcc"),
        )
        for mode in ("software", "mmio")
    }

    def run(label, target, args, expected=0):
        cmd = targets[target] + list(map(str, args))
        start = time.monotonic()
        env = os.environ.copy()
        env["XCAL_BUS_SEED"] = "2"
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, timeout=86400, env=env)
        stdout = BUILD / (label + ".stdout")
        stderr = BUILD / (label + ".stderr")
        stdout.write_bytes(r.stdout)
        stderr.write_bytes(r.stderr)
        files.extend([stdout, stderr])
        assert r.returncode == expected, (label, r.returncode, r.stdout, r.stderr)
        report = json.loads(r.stdout) if r.stdout else None
        row = {
            "label": label,
            "target": target,
            "expected_exit": expected,
            "exit_code": r.returncode,
            "command": cmd,
            "host_seconds": time.monotonic() - start,
            "result": report,
            "stdout": stdout.relative_to(ROOT).as_posix(),
            "stderr": stderr.relative_to(ROOT).as_posix(),
        }
        if target != "host":
            count = re.search(rb"XCAL_RV32 exit=\d+ instructions=(\d+)", r.stderr)
            bus = re.search(rb"XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)", r.stderr)
            assert count and bus
            row.update(
                instructions=int(count[1]),
                device_clocks=int(bus[1]),
                reads=int(bus[2]),
                writes=int(bus[3]),
            )
            if report:
                assert (row["writes"] > 0) == (target == "mmio")
        rows.append(row)
        print(
            "FILE_WORKFLOW_PASS",
            label,
            "seconds",
            round(row["host_seconds"], 2),
            flush=True,
        )
        return report

    matrices = ("1138_bus", "thermal1", "bcsstk18", "G2_circuit")
    # Each target starts from the CLI's zero initial vector. Independent
    # simulations can overlap; host wall time is not a performance metric.
    pool = ThreadPoolExecutor(max_workers=8)
    target_solves = {
        (name, target): pool.submit(
            run,
            name + "_" + target + "_solve",
            target,
            [
                "solve",
                ROOT / f"build/sparse/{name}.xcsr",
                BUILD / f"{name}_{target}.mtx",
                "jacobi" if name == "bcsstk18" else "ic0",
                "1e-8",
            ],
        )
        for name in matrices
        for target in ("software", "mmio")
    }
    certificates = []
    for name in matrices:
        data = ROOT / f"build/sparse/{name}.xcsr"
        solution = BUILD / (name + "_host.mtx")
        report = run(
            name + "_host_solve",
            "host",
            [
                "solve",
                data,
                solution,
                "jacobi" if name == "bcsstk18" else "ic0",
                "1e-8",
            ],
        )
        assert report["certificate_passed"]
        x = values(solution)
        exact_residual, exact_backward = exact_bounds(data, x)
        assert F(report["residual_inf_upper"]) >= exact_residual
        assert F(report["backward_error_upper"]) >= exact_backward
        certificates.append(
            {
                "matrix": name,
                "rows": len(x),
                "data_sha256": sha(data),
                "solution_sha256": sha(solution),
                "solution_binary64_sha256": hashlib.sha256(binary(x)).hexdigest(),
                "exact_residual_inf": str(exact_residual),
                "exact_backward_error": str(exact_backward),
            }
        )
        files.extend([data, solution])
        for target in targets:
            verified = run(
                name + "_" + target + "_verify",
                target,
                ["verify", data, solution, "1e-8"],
            )
            assert {
                k: v for k, v in report.items() if k not in ("iterations", "refinement_steps")
            } == {k: v for k, v in verified.items() if k not in ("iterations", "refinement_steps")}
        for target in ("software", "mmio"):
            rv_solution = BUILD / (name + "_" + target + ".mtx")
            actual = target_solves[name, target].result()
            assert actual == report and binary(values(rv_solution)) == binary(x)
            files.append(rv_solution)
    pool.shutdown()
    rows.sort(key=lambda row: row["label"])
    # A changed answer must produce a failed certificate and a nonzero status.
    good = BUILD / "1138_bus_host.mtx"
    bad = BUILD / "corrupted.mtx"
    lines = good.read_text().splitlines()
    lines[2] = "0"
    bad.write_text("\n".join(lines) + "\n")
    files.append(bad)
    for target in targets:
        report = run(
            "corrupted_" + target,
            target,
            ["verify", ROOT / "build/sparse/1138_bus.xcsr", bad, "1e-8"],
            4,
        )
        assert not report["certificate_passed"] and report["backward_error_upper"] > 1e-8
    # Actual finite-precision false zero, supplied through files, must fail 1e-33.
    data = BUILD / "false_zero.xcsr"
    solution = BUILD / "false_zero.mtx"
    data.write_bytes(b"XCSR64\0\1" + struct.pack("<5I2d", 1, 1, 0, 1, 0, 1 + 2**-52, 1))
    solution.write_text(
        "%%MatrixMarket matrix array real general\n1 1\n" + format(1 - 2**-52, ".17g") + "\n"
    )
    files.extend([data, solution])
    for target in targets:
        report = run("false_zero_" + target, target, ["verify", data, solution, "1e-33"], 4)
        assert report["residual_inf_upper"] == 2**-104 and report["backward_error_upper"] > 1e-33
    for cmd in targets.values():
        files.append(Path(cmd[-1]))
    with zipfile.ZipFile(out / "files.zip", "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in dict.fromkeys(files):
            z.write(p, p.relative_to(ROOT).as_posix())
    sources = [
        "tools/ecosystem_isa.py",
        "CMakeLists.txt",
        "cmake/rv32.cmake",
        "examples/xcal_tool.c",
        "src/linalg/xc_verify.c",
        "src/linalg/xc_sparse.c",
        "include/xc_verify.h",
        "src/reduction/xc_mmio_backend.c",
        "src/internal/xc_reduction_internal.h",
        "src/internal/xc_sparse_internal.h",
        "integrations/rv32emu/start.S",
        "integrations/rv32emu/syscalls.c",
        "integrations/rv32emu/linker.ld",
        "tools/test_file_workflow.py",
        "tools/matrix_reference.py",
    ]
    result = {
        "passed": True,
        "isa": args.isa,
        "isa_attributes": isa_attributes,
        "runs": rows,
        "certificates": certificates,
        "runner_sha256": sha(runner),
        "sources": {p: sha(ROOT / p) for p in sources},
        "archive_sha256": sha(out / "files.zip"),
        "artifacts": {p.relative_to(ROOT).as_posix(): sha(p) for p in dict.fromkeys(files)},
        "oracle": "Python Fraction, every CSR row, exact binary64 products and ratios",
        "measurement": "Instruction count and peripheral clocks are separate, not overall CPU cycles",
    }
    (out / "files.json").write_text(json.dumps(result, indent=2) + "\n")


if __name__ == "__main__":
    main()
