#!/usr/bin/env python3
"""Build the current clocked CPU from its explicit HDL source list."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
from test_calculus_hardware import verify_core_receipt

ROOT = Path(__file__).resolve().parents[1]


def main():
    build = ROOT / "build/cpu"
    build.mkdir(parents=True, exist_ok=True)
    # Verilator may emit fewer translation units after an HDL change.
    # Remove only its generated sources so an old unit cannot enter the link.
    for path in build.glob("Vcore*"):
        if path.suffix in (".cpp", ".h"):
            path.unlink()
    paths = [ROOT / p for p in json.loads((ROOT / "rtl/cpu_sources.json").read_text())]
    driver = ROOT / "tools/verilator_core.cpp"
    tool = os.environ.get("VERILATOR", "verilator_bin.exe" if os.name == "nt" else "verilator")
    command = [
        tool,
        "--cc",
        "--top-module",
        "rv32_xcal_core",
        "--prefix",
        "Vcore",
        "--Mdir",
        str(build),
        "-Wno-fatal",
        "-GENABLE_XACC=1",
        "-GENABLE_FMA=1",
        "-DXCAL_CVFPU",
        "-I" + str(ROOT / "vendor/cvfpu/common_cells/include"),
        *map(str, paths),
    ]
    include = Path(os.environ["VERILATOR_ROOT"]) / "include"
    executable = build / ("core.exe" if os.name == "nt" else "core")
    with (build / "generate.log").open("w") as log:
        subprocess.run(command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    compile_command = [
        os.environ.get("CXX", "g++"),
        "-std=c++17",
        "-O3",
        "-pthread",
        "-I" + str(build),
        "-I" + str(include),
        "-I" + str(include / "vltstd"),
        str(driver),
        *map(str, sorted(build.glob("*.cpp"))),
        str(include / "verilated.cpp"),
        str(include / "verilated_threads.cpp"),
        "-o",
        str(executable),
    ]
    with (build / "compile.log").open("w") as log:
        subprocess.run(compile_command, cwd=ROOT, stdout=log, stderr=subprocess.STDOUT, check=True)
    sources = {
        p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in [*paths, driver]
    }
    receipt = dict(
        variant="v13",
        sources=sources,
        executable_sha256=hashlib.sha256(executable.read_bytes()).hexdigest(),
        commands=[command, compile_command],
        builder_sha256=hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
    )
    verify_core_receipt(receipt)
    (build / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print("CLOCKED_CPU_BUILT", executable, flush=True)


if __name__ == "__main__":
    main()
