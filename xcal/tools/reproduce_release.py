#!/usr/bin/env python3
"""Build, validate, compare and package the complete MyCPU release."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shlex
import shutil
import subprocess
import sys
import zipfile

ROOT = Path(__file__).resolve().parents[1]
FINAL = ROOT / "build/final"
RELEASE = ROOT / "build/release"
SUFFIX = ".exe" if os.name == "nt" else ""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--stage", choices=("build", "validate", "compare", "package", "all"), default="all"
    )
    parser.add_argument("--rv32emu", type=Path)
    parser.add_argument(
        "--mycpu", type=Path, help="Fresh pinned upstream checkout for regression tests"
    )
    parser.add_argument("--bootcamp", type=Path, help="Fresh pinned bootcamp checkout")
    parser.add_argument("--flint-prefix", type=Path)
    parser.add_argument("--flint-source", type=Path)
    parser.add_argument("--jobs", type=int, default=2)
    parser.add_argument(
        "--dry-run", action="store_true", help="Print commands without changing files"
    )
    args = parser.parse_args()
    if args.jobs < 1:
        parser.error("--jobs must be positive")
    required = {
        "build": ("rv32emu",),
        "validate": ("mycpu", "bootcamp"),
        "compare": ("flint_prefix", "flint_source"),
        "package": (),
    }
    stages = tuple(required) if args.stage == "all" else (args.stage,)
    for stage in stages:
        for name in required[stage]:
            if getattr(args, name) is None:
                parser.error("--" + name.replace("_", "-") + " is required for " + stage)
            setattr(args, name, getattr(args, name).resolve())
    logs = RELEASE / "logs"
    if not args.dry_run:
        logs.mkdir(parents=True, exist_ok=True)
        (RELEASE / "ecosystem").mkdir(exist_ok=True)
        FINAL.mkdir(exist_ok=True)
    env = dict(os.environ, XCAL_ECOSYSTEM_RESULTS=str(RELEASE / "ecosystem"))
    runner = RELEASE / "ecosystem-runner" / ("xcal-rv32" + SUFFIX)
    host = RELEASE / "library-host"

    def run(label, command, runtime="native", extra_env=None):
        command = list(map(str, command))
        if args.dry_run:
            print(label + ": " + shlex.join(command))
            return
        local = dict(env)
        directory = local.get("XCAL_MSYS_BIN" if runtime == "msys" else "XCAL_NATIVE_BIN")
        if directory:
            local["PATH"] = directory + os.pathsep + local.get("PATH", "")
        if extra_env:
            local.update(extra_env)
        with (logs / (label + ".log")).open("w", encoding="utf-8") as log:
            log.write(shlex.join(command) + "\n")
            log.flush()
            subprocess.run(
                command, cwd=ROOT, env=local, stdout=log, stderr=subprocess.STDOUT, check=True
            )
        print("RELEASE_PASS", label, flush=True)

    def tool(label, script, *arguments, **kwargs):
        run(
            label,
            [sys.executable, "-X", "utf8", ROOT / "tools" / (script + ".py"), *arguments],
            **kwargs
        )

    def parallel(actions):
        with ThreadPoolExecutor(max_workers=args.jobs) as pool:
            for _ in pool.map(lambda action: action(), actions):
                pass

    def library(label, path, platform=None, backend="software"):
        command = ["cmake", "-S", ROOT, "-B", path, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release"]
        if platform:
            command += [
                "-DCMAKE_TOOLCHAIN_FILE=" + str(ROOT / "cmake/rv32.cmake"),
                "-DXCAL_PLATFORM=" + platform,
                "-DXCAL_BACKEND=" + backend,
                "-DXCAL_RISCV_ARCH=" + ("rv32im_zicsr" if platform == "mycpu" else "rv32im"),
            ]
        else:
            command += ["-DXCAL_BUILD_TESTS=ON", "-DCMAKE_C_COMPILER=" + env.get("CC", "gcc")]
        run(label + "-configure", command)
        run(label + "-build", ["cmake", "--build", path, "--parallel", "4"])

    def numerical(label):
        directory = host if label == "host" else FINAL / ("library-" + label)
        suffix = SUFFIX if label == "host" else ".elf"
        target, runtime = [], "native"
        if label in ("software", "custom1"):
            config = "software" if label == "software" else "xacc"
            target = [
                "--runner",
                ROOT / "build/mycpu/final" / config / ("core" + SUFFIX),
                "--runner-arg=+max_cycles=1000000000000",
            ]
        elif label == "mmio":
            target, runtime = ["--runner", runner], "msys"
        bits = "128" if label in ("software", "custom1") else "128,512"
        for suite, script, extra, name in (
            ("functional", "test_calculus", [], "xcal"),
            (
                "integrals",
                "test_integrals",
                ["--bits", bits, "--pieces", directory / ("piecewise-integral" + suffix)],
                "xcal",
            ),
            ("roots", "test_roots", ["--bits", bits], "xcal"),
            (
                "modes",
                "test_public_modes",
                ["--split-exe", directory / ("split-integral" + suffix), "--workers", str(args.jobs)],
                "xcal",
            ),
            ("heat", "test_heat_pipeline", [], "heat-pipeline"),
        ):
            tool(
                suite + "-" + label,
                script,
                "--exe",
                directory / (name + suffix),
                *target,
                *extra,
                "--timeout",
                "14400",
                "--output",
                FINAL / (suite + "-" + label + ".json"),
                runtime=runtime
            )

    if "build" in stages:
        library("host", host)
        for backend, platform in (
            ("software", "mycpu"),
            ("custom1", "mycpu"),
            ("mmio", "rv32emu"),
            ("rv32emu-software", "rv32emu"),
        ):
            library(
                backend,
                FINAL / ("library-" + backend),
                platform,
                "software" if backend == "rv32emu-software" else backend,
            )
        # These paths identify the programs executed by the complete matrix workflow.
        for backend in ("mmio", "rv32emu-software", "custom1"):
            if not args.dry_run:
                target = RELEASE / ("library-" + backend)
                target.mkdir(exist_ok=True)
                for filename in ("libxcal.a", "xcal.elf"):
                    shutil.copyfile(FINAL / ("library-" + backend) / filename, target / filename)
        tool("mycpu", "build_cpu", "--output", ROOT / "build/mycpu/final")
        if not args.dry_run:
            from reproduce_ecosystem import prepare_upstream

            prepare_upstream(args.rv32emu)
        else:
            print("prepare pinned rv32emu checkout:", args.rv32emu)
        ecosystem_env = {
            "CC": env.get("ECOSYSTEM_CC", "gcc"),
            "CXX": env.get("ECOSYSTEM_CXX", "g++"),
        }
        if os.name == "nt":
            wrapper = (ROOT / "tools/clang_format_msys.sh").as_posix()
            ecosystem_env.update(
                XCAL_CLANG_FORMAT_NATIVE=env.get("CLANG_FORMAT", "clang-format-20"),
                CLANG_FORMAT="/" + wrapper[0].lower() + wrapper[2:],
            )
        tool(
            "rv32emu",
            "build_ecosystem",
            "--rv32emu",
            args.rv32emu,
            "--output",
            RELEASE / "ecosystem-runner",
            runtime="msys",
            extra_env=ecosystem_env,
        )
        tool("datasets", "fetch_datasets")
        for name in ("1138_bus", "thermal1", "bcsstk18", "G2_circuit"):
            tool(
                "convert-" + name,
                "prepare_sparse",
                ROOT / "build/datasets" / (name + ".tar.gz"),
                "--name",
                name,
                "--output",
                ROOT / "build/sparse" / (name + ".xcsr"),
            )
        # Public source fixtures are inputs, never imported measured results.
        if not args.dry_run:
            destination = FINAL / "public-sources"
            if not destination.exists():
                destination.mkdir()
                with zipfile.ZipFile(ROOT / "results/release/performance.zip") as archive:
                    for name in archive.namelist():
                        if name.startswith("build/final/public-sources/"):
                            (destination / Path(name).name).write_bytes(archive.read(name))
            pins = json.loads((ROOT / "data/public_source_pins.json").read_text())
            for key, name in (
                ("test_int", "test_int.c"),
                ("quadpack", "quadpack.f90"),
                ("toms748", "test_toms748_solve.cpp"),
            ):
                assert (
                    hashlib.sha256((destination / name).read_bytes()).hexdigest()
                    == pins[key]["sha256"]
                )

    if "validate" in stages:
        run("host-contracts", ["ctest", "--test-dir", host, "--output-on-failure"])
        parallel(
            [
                lambda label=label: numerical(label)
                for label in ("host", "software", "custom1", "mmio")
            ]
        )
        tool("install", "test_install", "--library-build", host, "--build", FINAL / "package")
        tool(
            "applications",
            "test_ecosystem",
            "--runner",
            runner,
            "--library",
            FINAL / "library-mmio/libxcal.a",
            "--build",
            RELEASE / "apps",
            runtime="msys",
        )
        tool(
            "adaptive",
            "test_adaptive_target",
            "--runner",
            runner,
            "--software-library",
            FINAL / "library-rv32emu-software",
            "--mmio-library",
            FINAL / "library-mmio",
            runtime="msys",
        )
        tool(
            "files",
            "test_file_workflow",
            "--host",
            host / ("xcal" + SUFFIX),
            "--software",
            RELEASE / "library-rv32emu-software/xcal.elf",
            "--mmio",
            RELEASE / "library-mmio/xcal.elf",
            "--runner",
            runner,
            "--build",
            RELEASE / "files",
            "--output",
            RELEASE / "ecosystem",
            runtime="msys",
        )
        for stage in ("context", "multipliers", "dispatch", "core", "sparse"):
            output = FINAL / "hardware" if stage in ("core", "sparse") else RELEASE / "hardware"
            tool(
                "hardware-" + stage,
                "test_calculus_hardware",
                stage,
                "--library-root",
                FINAL,
                "--output",
                output,
                "--matrices",
                "1138_bus",
            )
        native_acc = FINAL / ("acc.dll" if os.name == "nt" else "acc.so")
        run(
            "acc-reference",
            [
                env.get("CC", "gcc"),
                "-shared",
                "-fPIC",
                "-O2",
                "-Iinclude",
                "src/reduction/xc_acc.c",
                "-o",
                native_acc,
            ],
        )
        for mode in ("serial", "parallel"):
            tool(
                "acc-" + mode,
                "test_accumulator",
                "--library",
                native_acc,
                *(["--parallel-multiplier"] if mode == "parallel" else [])
            )
        tool(
            "axi",
            "test_axi",
            "--model",
            RELEASE / "ecosystem-runner/model",
            "--output",
            ROOT / "build/unified/axi-tests",
        )
        tool(
            "upstream",
            "test_mycpu_upstream",
            "--mycpu",
            args.mycpu,
            "--bootcamp",
            args.bootcamp,
            "--output",
            FINAL / "upstream",
        )
        tool(
            "fma",
            "test_fma",
            "--runner",
            ROOT / "build/mycpu/final/software" / ("core" + SUFFIX),
            "--library",
            FINAL / "library-software/libxcal.a",
            "--mycpu",
        )
        tool("public-accumulator", "test_public_accumulator")

    if "compare" in stages:
        tool(
            "public-iss",
            "benchmark_public",
            "all",
            "--flint-prefix",
            args.flint_prefix,
            "--flint-source",
            args.flint_source,
            "--flint-without-lll",
            "--runner",
            runner,
            "--xcal-library",
            FINAL / "library-rv32emu-software/libxcal.a",
            "--output",
            FINAL / "public-iss",
            runtime="msys",
        )
        tool(
            "analytic-iss",
            "benchmark_analytic",
            "--base",
            FINAL / "public-iss",
            "--references",
            FINAL / "public-iss/results.json",
            "--runner",
            runner,
            "--output",
            FINAL / "analytic-iss",
            runtime="msys",
        )
        tool(
            "public-t4",
            "benchmark_mycpu",
            "--libraries",
            FINAL,
            "--flint-prefix",
            args.flint_prefix,
            "--flint-source",
            args.flint_source,
            "--tuning",
            FINAL / "public-iss/results.json",
            "--output",
            FINAL / "public-t4",
        )
        tool(
            "analytic-t4",
            "benchmark_analytic",
            "--base",
            FINAL / "public-t4/software",
            "--references",
            FINAL / "public-iss/results.json",
            "--runner",
            ROOT / "build/mycpu/final/software" / ("core" + SUFFIX),
            "--bits",
            "128",
            "--tuning",
            FINAL / "analytic-iss/results.json",
            "--output",
            FINAL / "analytic-t4",
        )
        tool(
            "exact-software",
            "benchmark_exact",
            "--runner",
            runner,
            "--libraries",
            FINAL,
            runtime="msys",
        )
        for stage in ("build", "solve", "physical"):
            tool(
                "public-hardware-" + stage,
                "benchmark_hardware",
                stage,
                "--program",
                FINAL / "hardware/sparse-custom1.elf",
            )
        tool(
            "physical",
            "measure_cpu_physical",
            "--models",
            ROOT / "build/mycpu/final",
            "--output",
            ROOT / "build/mycpu/physical-final",
        )

    if "package" in stages:
        for script in ("bind_release", "report_results", "archive_calculus", "check_calculus"):
            tool(script, script)


if __name__ == "__main__":
    main()
