"""Run from xcal. Build the native tests and four bare-metal configurations."""

from pathlib import Path
import concurrent.futures as cf
import subprocess as sp

base = Path("build/candidate")


def build(mode):
    target = base / mode
    target.mkdir(parents=True, exist_ok=True)
    opts = ["-DCMAKE_BUILD_TYPE=Release"]
    if mode == "host":
        opts += ["-DXCAL_BUILD_TESTS=ON"]
    else:
        opts += [
            "-DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake",
            "-DXCAL_BACKEND=" + ("software" if mode == "iss" else mode),
        ]
        if mode == "iss":
            opts += ["-DXCAL_PLATFORM=rv32emu", "-DXCAL_RISCV_ARCH=rv32im"]
    with (target / "compile.log").open("w") as log:
        for command in [
            ["cmake", "-S", ".", "-B", target, "-G", "Ninja", *opts],
            ["cmake", "--build", target, "--parallel", "3"],
        ]:
            if sp.call(command, stdout=log, stderr=sp.STDOUT):
                raise RuntimeError(target)
    print(mode, "built", flush=True)


if __name__ == "__main__":
    with cf.ThreadPoolExecutor(4) as pool:
        list(pool.map(build, ["host", "custom1", "software", "iss", "mmio"]))
    sp.run(["ctest", "--test-dir", base / "host", "--output-on-failure"], check=True)
