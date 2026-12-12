#!/usr/bin/env python3
"""Execute the complete original-RHS thermal application through the public CLI."""
import hashlib, json, os, re, subprocess, time, zipfile
import argparse
from pathlib import Path
from ecosystem_isa import ISAS, library_directory
from test_file_workflow import values, binary, exact_bounds
from fractions import Fraction

ROOT = Path(__file__).resolve().parents[1]


def sha(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--isa", choices=ISAS, default="rv32im")
    args = parser.parse_args()
    build = ROOT / "build/ecosystem/thermal"
    build.mkdir(parents=True, exist_ok=True)
    out = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    runner = ROOT / "build/ecosystem" / ("xcal-rv32.exe" if os.name == "nt" else "xcal-rv32")
    elf = library_directory(ROOT, args.isa, "mmio") / "xcal.elf"
    data = ROOT / "build/sparse/thermal1.xcsr"
    # Archive the actual ELF at launch; later builds cannot change its provenance.
    frozen = build / "xcal.elf"
    frozen.write_bytes(elf.read_bytes())
    solution = build / "solution.mtx"
    stdout = build / "stdout.json"
    stderr = build / "stderr.log"
    cmd = [str(runner), str(frozen), "solve", str(data), str(solution), "ic0", "1e-8"]
    sources = [
        "tools/ecosystem_isa.py",
        "CMakeLists.txt",
        "cmake/rv32.cmake",
        "examples/xcal_tool.c",
        "src/linalg/xc_verify.c",
        "src/linalg/xc_sparse.c",
        "src/reduction/xc_acc.c",
        "src/reduction/xc_mmio_backend.c",
        "src/internal/xc_reduction_internal.h",
        "src/internal/xc_sparse_internal.h",
        "include/xc_verify.h",
        "integrations/rv32emu/start.S",
        "integrations/rv32emu/syscalls.c",
        "integrations/rv32emu/linker.ld",
        "tools/run_thermal_ecosystem.py",
    ]
    source_hashes = {p: sha(ROOT / p) for p in sources}
    start = time.monotonic()
    print("FULL_THERMAL_RV32_STARTED", len(data.read_bytes()), "input bytes", flush=True)
    env = os.environ.copy()
    env["XCAL_BUS_SEED"] = "0"
    with stdout.open("wb") as f, stderr.open("wb") as e:
        r = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=e, timeout=28800, env=env)
    elapsed = time.monotonic() - start
    assert r.returncode == 0, (r.returncode, stdout.read_text(), stderr.read_text())
    report = json.loads(stdout.read_text())
    assert report["certificate_passed"] and report["n"] == 82654
    host = ROOT / "build/ecosystem/files/thermal1_host.mtx"
    assert binary(values(solution)) == binary(values(host)), "Whole solution differs from host"
    residual, backward = exact_bounds(data, values(solution))
    assert (
        Fraction(report["residual_inf_upper"]) >= residual
        and Fraction(report["backward_error_upper"]) >= backward
    )
    text = stderr.read_text()
    instructions = int(re.search(r"instructions=(\d+)", text)[1])
    bus = re.search(r"XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)", text)
    assert bus and int(bus[3]) > 0
    files = [frozen, data, solution, stdout, stderr]
    archive = out / "thermal_complete.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for file in files:
            z.write(file, file.relative_to(ROOT).as_posix())
    result = {
        "passed": True,
        "isa": args.isa,
        "result": report,
        "complete_solution_bit_match": True,
        "command": cmd,
        "host_seconds": elapsed,
        "instructions": instructions,
        "device_clocks": int(bus[1]),
        "reads": int(bus[2]),
        "writes": int(bus[3]),
        "sources": source_hashes,
        "runner_sha256": sha(runner),
        "artifacts": {p.relative_to(ROOT).as_posix(): sha(p) for p in files},
        "archive_sha256": sha(archive),
        "exact_backward_error": str(backward),
        "rhs": "Original Schmid/thermal1 data, no constructed physical load",
        "measurement": args.isa.upper()
        + " ISA plus actual Chisel/AXI RTL; accumulator identified by build.json; instructions and device clocks are separate",
    }
    (out / "thermal_complete.json").write_text(json.dumps(result, indent=2) + "\n")
    print("FULL_THERMAL_RV32_PASS", report, "host_seconds", elapsed, flush=True)


if __name__ == "__main__":
    main()
