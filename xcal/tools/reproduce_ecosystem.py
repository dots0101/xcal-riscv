#!/usr/bin/env python3
"""One entry point for the installable library and official rv32emu integration.

Default: build the host package, run independent arithmetic/failure tests and
the documented file example. --rv32emu enables the pinned RTL integration.
--thermal executes the long full thermal solve after its smaller regressions.
Performance and physical experiments retain their frozen, separate recipes.
"""
import argparse, hashlib, json, os, shlex, subprocess, sys
from pathlib import Path
from ecosystem_isa import ISAS, library_directory

ROOT = Path(__file__).resolve().parents[1]


def run(command, cwd=ROOT):
    subprocess.run(list(map(str, command)), cwd=cwd, check=True)


def prepare_upstream(path):
    lock = json.loads((ROOT / "integrations/rv32emu/UPSTREAM.json").read_text())

    def checkout(where, spec):
        if not where.exists():
            run(["git", "clone", "--no-checkout", spec["url"], where])
            run(["git", "checkout", "--detach", spec["commit"]], where)
        actual = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=where, text=True).strip()
        assert actual == spec["commit"], f"Use a dedicated pinned checkout: {where}"
        assert not subprocess.check_output(
            ["git", "diff", "--name-only", "HEAD"], cwd=where, text=True
        ).strip(), f"Preserve and review local edits first: {where}"

    checkout(path, lock["rv32emu"])
    checkout(path / "tools/kconfig", lock["kconfig"])
    run(["git", "submodule", "update", "--init", "--depth", "1", *lock["submodules"]], path)
    for sub, pin in lock["submodules"].items():
        assert (
            subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=path / sub, text=True).strip()
            == pin
        )
    # clang-format-20 (or CLANG_FORMAT) keeps auto-generated tracked decoder
    # content identical to the pinned revision. The build itself stays upstream.
    cmd = ["make", "mini_defconfig"]
    if os.name == "nt":
        cmd = [
            os.environ.get("MSYS_BASH", r"C:\msys64\usr\bin\bash.exe"),
            "-c",
            "export PATH=/usr/bin:$PATH\n" + shlex.join(cmd),
        ]
    run(cmd, path)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--rv32emu", type=Path, help="dedicated pinned upstream checkout; cloned if absent"
    )
    p.add_argument(
        "--isa",
        choices=ISAS,
        default="rv32im",
        help="rv32im matches the course CPU without floating-point instructions",
    )
    p.add_argument("--accumulator", choices=("v13",), default="v13")
    p.add_argument(
        "--thermal", action="store_true", help="also run the complete original-RHS thermal solve"
    )
    p.add_argument(
        "--full-software",
        action="store_true",
        help="also run both large complete standard-RV32 software solves",
    )
    a = p.parse_args()
    if a.thermal and not a.rv32emu:
        p.error("--thermal requires --rv32emu")
    if a.full_software and not a.rv32emu:
        p.error("--full-software requires --rv32emu")
    records = Path(os.environ.setdefault("XCAL_ECOSYSTEM_RESULTS", str(ROOT / "results/replay")))
    records.mkdir(parents=True, exist_ok=True)
    cc = os.environ.get("CC", "gcc")
    host = ROOT / "build/library-host"
    run(
        [
            "cmake",
            "-S",
            ROOT,
            "-B",
            host,
            "-G",
            "Ninja",
            "-DCMAKE_BUILD_TYPE=Release",
            "-DCMAKE_C_COMPILER=" + cc,
        ]
    )
    run(["cmake", "--build", host, "--parallel", "4"])
    run([sys.executable, "tests/test_verify.py"])
    run([sys.executable, "tests/test_adaptive_verify.py", "--method", "adaptive"])
    run([sys.executable, "tools/test_install.py"])
    suffix = ".exe" if os.name == "nt" else ""
    test = ROOT / "build/ecosystem" / ("test_certified" + suffix)
    run(
        [
            cc,
            "-std=c11",
            "-O2",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-Iinclude",
            "tests/test_certified.c",
            host / "libxcal.a",
            "-o",
            test,
        ]
    )
    run([test])
    run(
        [
            sys.executable,
            "tools/import_matrix.py",
            "examples/data/two_nodes.mtx",
            "build/ecosystem/two_nodes.xcsr",
            "--rhs",
            "examples/data/two_nodes_rhs.mtx",
        ]
    )
    run(
        [
            host / ("xcal" + suffix),
            "solve",
            "build/ecosystem/two_nodes.xcsr",
            "build/ecosystem/two_nodes_solution.mtx",
        ]
    )
    if not a.rv32emu:
        return
    upstream = a.rv32emu.resolve()
    prepare_upstream(upstream)
    for mode in ("software", "mmio"):
        build = library_directory(ROOT, a.isa, mode)
        run(
            [
                "cmake",
                "-S",
                ROOT,
                "-B",
                build,
                "-G",
                "Ninja",
                "-DCMAKE_BUILD_TYPE=Release",
                "-DCMAKE_TOOLCHAIN_FILE=" + str(ROOT / "cmake/rv32.cmake"),
                "-DXCAL_BACKEND=" + mode,
                "-DXCAL_RISCV_ARCH=" + a.isa,
            ]
        )
        run(["cmake", "--build", build, "--parallel", "4"])
    # The host package may use UCRT/MinGW, while upstream rv32emu needs the
    # POSIX MSYS compiler. Do not leak host CC into recursive upstream make.
    saved_cc = os.environ.get("CC")
    saved_format = os.environ.get("CLANG_FORMAT")
    os.environ["CC"] = os.environ.get("ECOSYSTEM_CC", "gcc")
    if os.name == "nt":
        os.environ["XCAL_CLANG_FORMAT_NATIVE"] = saved_format or "clang-format-20"
        wrapper = (ROOT / "tools/clang_format_msys.sh").as_posix()
        os.environ["CLANG_FORMAT"] = "/" + wrapper[0].lower() + wrapper[2:]
    try:
        run(
            [
                sys.executable,
                "tools/build_ecosystem.py",
                "--rv32emu",
                upstream,
                "--isa",
                a.isa,
                "--accumulator",
                a.accumulator,
            ]
        )
    finally:
        for key, value in (("CC", saved_cc), ("CLANG_FORMAT", saved_format)):
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
    assert not subprocess.check_output(
        ["git", "diff", "--name-only", "HEAD"], cwd=upstream, text=True
    ).strip(), "Upstream build changed tracked bytes; check pinned clang-format-20"
    run([sys.executable, "tools/test_ecosystem.py", "--isa", a.isa])
    run(
        [
            sys.executable,
            "tools/test_adaptive_target.py",
            "--runner",
            ROOT / "build/ecosystem" / ("xcal-rv32.exe" if os.name == "nt" else "xcal-rv32"),
            "--isa",
            a.isa,
        ]
    )
    run([sys.executable, "tools/fetch_datasets.py"])
    for name in ("1138_bus", "thermal1", "bcsstk18", "G2_circuit"):
        archive = ROOT / f"build/datasets/{name}.tar.gz"
        if not archive.exists():
            raise FileNotFoundError(
                f"Obtain the pinned SuiteSparse archive in the report: {archive}"
            )
        run(
            [
                sys.executable,
                "tools/prepare_sparse.py",
                archive,
                "--name",
                name,
                "--output",
                ROOT / f"build/sparse/{name}.xcsr",
            ]
        )
    run([sys.executable, "tools/test_file_workflow.py", "--isa", a.isa])
    if a.full_software:
        run([sys.executable, "tools/test_full_software.py", "--isa", a.isa])
    if a.thermal:
        run([sys.executable, "tools/run_thermal_ecosystem.py", "--isa", a.isa])
    run([sys.executable, "tools/archive_ecosystem.py"])


if __name__ == "__main__":
    main()
