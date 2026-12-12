#!/usr/bin/env python3
"""Freeze current calculus sources, complete outputs, executables and receipts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host-report", type=Path, required=True)
    parser.add_argument("--rv32-report", type=Path, required=True)
    parser.add_argument("--mmio-report", type=Path, required=True)
    parser.add_argument("--comparison", type=Path, required=True)
    parser.add_argument("--hardware", type=Path, required=True)
    parser.add_argument("--pipeline", type=Path, default=ROOT / "build/heat-pipeline")
    parser.add_argument("--public", type=Path, default=ROOT / "build/public-final")
    parser.add_argument("--public-lto", type=Path, default=ROOT / "build/public-lto")
    parser.add_argument("--public-modes", type=Path, required=True)
    parser.add_argument("--ablation-base", type=Path)
    parser.add_argument("--ablation-direct", type=Path)
    parser.add_argument(
        "--host-exe",
        type=Path,
        default=ROOT / "build/library-host" / ("xcal.exe" if os.name == "nt" else "xcal"),
    )
    parser.add_argument(
        "--rv32-exe", type=Path, default=ROOT / "build/library-rv32im-software/xcal.elf"
    )
    parser.add_argument(
        "--mmio-exe", type=Path, default=ROOT / "build/library-rv32im-mmio/xcal.elf"
    )
    parser.add_argument("--output", type=Path, default=ROOT / "results/calculus")
    parser.add_argument(
        "--runner",
        type=Path,
        default=ROOT / "build/ecosystem" / ("xcal-rv32.exe" if os.name == "nt" else "xcal-rv32"),
    )
    args = parser.parse_args()
    files = {}
    for directory in (
        "src",
        "include",
        "examples",
        "tests",
        "tools",
        "cmake",
        "data",
        "integrations/rv32emu",
        "integrations/mycpu",
        "rtl",
        "vendor/libbf-2025-06-03",
        "vendor/musl-1.2.5",
    ):
        for path in (ROOT / directory).rglob("*"):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                files["sources/" + path.relative_to(ROOT).as_posix()] = path
    files["sources/CMakeLists.txt"] = ROOT / "CMakeLists.txt"
    for name, path in [
        ("runner.exe", args.runner),
        ("runner_build.json", ROOT / "results/replay/build.json"),
        ("host.json", args.host_report),
        ("rv32.json", args.rv32_report),
        ("mmio.json", args.mmio_report),
        ("mmio.elf", args.mmio_exe),
        ("host.exe", args.host_exe),
        ("rv32.elf", args.rv32_exe),
        ("package.json", ROOT / "results/replay/package.json"),
        ("files.json", ROOT / "results/replay/files.json"),
        ("files.zip", ROOT / "results/replay/files.zip"),
        ("applications.json", ROOT / "results/replay/applications.json"),
        ("applications.zip", ROOT / "results/replay/applications.zip"),
    ]:
        files["validation/" + name] = path
    for backend, directory, suffix in (
        ("host", "library-host", ".exe" if os.name == "nt" else ""),
        ("software", "library-rv32im-software", ".elf"),
        ("mmio", "library-rv32im-mmio", ".elf"),
    ):
        files[f"public-modes/{backend}.json"] = args.public_modes / f"{backend}.json"
        files[f"public-modes/{backend}-split"] = (
            ROOT / "build" / directory / ("split-integral" + suffix)
        )
    generated = ROOT / "build/ecosystem/mycpu/build/generated"
    for name in ("xc_acc_v13_unit.sv", "xc_acc_axi.sv", "XaccPeripheral.sv"):
        files["validation/generated/" + name] = generated / name
    for name in ("chisel.log", "firtool.log"):
        files["validation/" + name] = ROOT / "build/ecosystem" / name
    files["validation/contracts.log"] = ROOT / "build/library-host/Testing/Temporary/LastTest.log"
    for name in ("serial", "parallel"):
        for suffix in (".json", ".log", "_negative.log"):
            files["validation/accumulator/" + name + suffix] = (
                ROOT / "build/accumulator" / (name + suffix)
            )
    if (ROOT / "build/cpu/rebuilt-root.log").exists():
        for name in ("build.json", "rebuilt-root.log", "rebuilt-root.out"):
            files["validation/cpu-rebuild/" + name] = ROOT / "build/cpu" / name
        files["validation/cpu-rebuild/core.exe"] = (
            ROOT / "build/cpu" / ("core.exe" if os.name == "nt" else "core")
        )
    for label, directory in (("base", args.ablation_base), ("direct", args.ablation_direct)):
        if directory is None:
            continue
        for path in directory.iterdir():
            if (
                path.name in ("build.json", "probe.json", "xcal.elf", "xcal_sources.zip")
                or path.suffix == ".h"
                or ("_xcal_" in path.name and path.suffix in (".log", ".out"))
            ):
                files["ablations/" + label + "/" + path.name] = path
    for backend in ("software", "custom1", "software-lto"):
        files["validation/" + backend + ".a"] = ROOT / f"build/library-rv32im-{backend}/libxcal.a"
    for label, directory in [
        ("comparison", args.comparison),
        ("hardware", args.hardware),
        ("pipeline", args.pipeline),
        ("public", args.public),
        ("public-lto", args.public_lto),
    ]:
        for path in directory.rglob("*"):
            if (
                path.is_file()
                and "prior" not in path.relative_to(directory).parts
                and path.suffix
                in (
                    ".json",
                    ".out",
                    ".log",
                    ".elf",
                    ".exe",
                    ".zip",
                    ".h",
                    ".map",
                )
            ):
                files[label + "/" + path.relative_to(directory).as_posix()] = path
    if "hardware/core/simulator_build.json" not in files:
        files["hardware/core/simulator_build.json"] = ROOT / "data/reference/cpu_build.json"
    args.output.mkdir(parents=True, exist_ok=True)
    hashes = {}
    with zipfile.ZipFile(args.output / "evidence.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name, path in sorted(files.items()):
            content = path.read_bytes()
            hashes[name] = hashlib.sha256(content).hexdigest()
            archive.writestr(name, content)
    report = dict(
        format_version=1,
        artifacts=hashes,
        archive_sha256=hashlib.sha256((args.output / "evidence.zip").read_bytes()).hexdigest(),
        historical_matrix_revision="b4032e7d2b696028fc30cc491c06be194886ed3d",
    )
    (args.output / "manifest.json").write_text(json.dumps(report, indent=2) + "\n")
    print("CALCULUS_EVIDENCE_ARCHIVED", len(files), flush=True)


if __name__ == "__main__":
    main()
