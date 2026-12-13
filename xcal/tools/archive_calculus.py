#!/usr/bin/env python3
"""Package one release's selected evidence; omit build caches and old releases."""
import argparse
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def source_files():
    directories = (
        "src",
        "include",
        "examples",
        "tests",
        "tools",
        "cmake",
        "rtl",
        "integrations",
        "vendor",
        "benchmarks",
        "data",
    )
    ignored = {"target", "build", "__pycache__", ".git", ".bsp", ".metals", "reference"}
    for directory in directories:
        for path in sorted((ROOT / directory).rglob("*")):
            if path.is_file() and not ignored.intersection(path.relative_to(ROOT).parts):
                if path.suffix not in (".pyc", ".class"):
                    yield path
    yield ROOT / "CMakeLists.txt"
    yield ROOT / "requirements-test.txt"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "results/release")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    groups = {}

    def add(group, pattern):
        paths = [p for p in ROOT.glob(pattern) if p.is_file()]
        if not paths and pattern.endswith(".exe"):
            paths = [p for p in ROOT.glob(pattern[:-4]) if p.is_file()]
        if not paths:
            raise FileNotFoundError(pattern)
        for path in paths:
            if "__pycache__" not in path.parts:
                groups.setdefault(group, {})[path.relative_to(ROOT).as_posix()] = path

    for target in ("host", "software", "custom1", "mmio"):
        for suite in ("functional", "integrals", "roots", "modes", "heat"):
            name = f"build/final/{suite}-{target}.json"
            if not json.loads((ROOT / name).read_text())["passed"]:
                raise ValueError("Unfinished validation: " + name)
            add("calculus", name)
            for row in json.loads((ROOT / name).read_text()).get("negative_controls", []):
                if "captured_from" in row:
                    add("calculus", row["captured_from"])
    for backend in ("software", "custom1", "mmio", "rv32emu-software"):
        for pattern in ("*.elf", "libxcal.a", "CMakeCache.txt"):
            add("calculus", f"build/final/library-{backend}/{pattern}")
    for pattern in (
        "xcal.exe",
        "heat-pipeline.exe",
        "split-integral.exe",
        "piecewise-integral.exe",
        "libxcal.a",
        "Testing/Temporary/LastTest.log",
    ):
        add("calculus", "build/release/library-host/" + pattern)
    for directory in (
        "public-iss",
        "public-t4",
        "analytic-iss",
        "analytic-t4",
        "exact-software",
        "binding",
        "fma",
        "public-accumulator",
    ):
        for path in (ROOT / "build/final" / directory).rglob("*"):
            if path.is_file() and path.suffix in (
                ".json",
                ".elf",
                ".exe",
                ".log",
                ".out",
                ".txt",
                ".zip",
                ".h",
                ".c",
                ".sv",
                ".mtx",
            ):
                add("performance", path.relative_to(ROOT).as_posix())
    for directory in ("public-primitive", "public-analytic"):
        if (ROOT / "build" / directory / "results.json").exists():
            add("performance", f"build/{directory}/results.json")
    add("performance", "build/final/public-sources/*")
    for directory in (
        "build/mycpu/final",
        "build/mycpu/physical-final",
        "build/release/polkadot",
        "build/final/hardware",
        "build/unified/axi-tests",
        "build/final/upstream",
    ):
        for path in (ROOT / directory).rglob("*"):
            if path.is_file() and (
                path.name == "core"
                or path.suffix
                in (
                    ".json",
                    ".elf",
                    ".exe",
                    ".log",
                    ".out",
                    ".txt",
                    ".sv",
                    ".cpp",
                    ".c",
                    ".py",
                    ".h",
                    ".mtx",
                )
            ):
                add("hardware", path.relative_to(ROOT).as_posix())
    for name in ("context", "dispatch", "products"):
        add("hardware", f"build/release/hardware/{name}.json")
    for pattern in ("context*", "p*-n*", "products*", "mul*"):
        paths = list((ROOT / "build/release/hardware").glob(pattern))
        for path in paths:
            if path.is_file():
                add("hardware", path.relative_to(ROOT).as_posix())
    for name in ("serial", "parallel"):
        for suffix in (".json", ".log", "_negative.log"):
            add("hardware", f"build/accumulator/{name}{suffix}")
    for name in (
        "build.json",
        "applications.json",
        "applications.zip",
        "files.json",
        "files.zip",
        "package.json",
        "adaptive_target.json",
        "adaptive_target.zip",
    ):
        add("applications", "build/release/ecosystem/" + name)
    for backend in ("mmio", "rv32emu-software", "custom1"):
        for name in ("libxcal.a", "xcal.elf"):
            add("applications", f"build/release/library-{backend}/{name}")
    add("applications", "build/release/ecosystem-runner/xcal-rv32.exe")
    add("applications", "build/release/ecosystem-runner/mycpu/build/generated/*.sv")
    for pattern in ("*.cpp", "*.h"):
        add("applications", "build/release/ecosystem-runner/model/" + pattern)
    add("applications", "data/reference/binary64_applications.json")
    index = dict(
        format=1,
        sources={p.relative_to(ROOT).as_posix(): digest(p.read_bytes()) for p in source_files()},
        archives={},
    )
    for group, paths in groups.items():
        archive = args.output / (group + ".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as stream:
            for name, path in sorted(paths.items()):
                entry = zipfile.ZipInfo(name, (2026, 12, 13, 0, 0, 0))
                entry.compress_type = zipfile.ZIP_DEFLATED
                stream.writestr(entry, path.read_bytes())
        if archive.stat().st_size >= 100_000_000:
            raise ValueError("Split evidence group below GitHub's file limit: " + group)
        index["archives"][archive.name] = dict(
            sha256=digest(archive.read_bytes()),
            artifacts={name: digest(path.read_bytes()) for name, path in sorted(paths.items())},
        )
        print("ARCHIVED", group, len(paths), archive.stat().st_size, flush=True)
    (args.output / "index.json").write_text(json.dumps(index, indent=2) + "\n")


if __name__ == "__main__":
    main()
