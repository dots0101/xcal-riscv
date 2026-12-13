"""Build five matched models from the RTL used in area.py."""

from area import root, source, out, run
from pathlib import Path
import concurrent.futures as cf
import os


def build(name):
    d = out / name
    d.mkdir(exist_ok=True, parents=True)
    (d / "core.sv").write_text(source(name), newline="\n")
    inc = Path(os.environ["VERILATOR_ROOT"]) / "include"
    run(
        [
            os.environ.get("VERILATOR", "verilator_bin"),
            "--cc",
            "--assert",
            "-Wno-fatal",
            "--top-module",
            "XcalCore",
            "--prefix",
            "Vcore",
            "--Mdir",
            "model",
            "core.sv",
        ],
        d,
        "elaborate.log",
    )
    run(
        [
            os.environ.get("CXX", "g++"),
            "-std=c++17",
            "-O3",
            "-pthread",
            "-DVL_TIME_CONTEXT",
            "-Imodel",
            "-I" + str(inc),
            "-I" + str(inc / "vltstd"),
            root / "integrations/mycpu/sim.cpp",
            *sorted((d / "model").glob("Vcore*.cpp")),
            inc / "verilated.cpp",
            inc / "verilated_threads.cpp",
            "-o",
            "core.exe",
        ],
        d,
        "compile.log",
    )
    print(name, flush=True)


if __name__ == "__main__":
    with cf.ThreadPoolExecutor(3) as pool:
        list(pool.map(build, ["imac", "software", "xacc", "scan", "exact"]))
