"""Immutable inputs shared by the CPU, public-integral and mixed experiments."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "data/controls.zip"
REVISION = "f98339e41d660ae66af673be11f86ac181967da2"
MEMBERS = {
    "performance": {
        "public.json": "build/final/public-iss/results.json",
        "public_cases.h": "build/final/public-iss/public_cases.h",
        "public_flint_callbacks.h": "build/final/public-iss/public_flint_callbacks.h",
    },
    "hardware": {
        "software.sv": "build/mycpu/final/software/XcalCore.sv",
        "xacc.sv": "build/mycpu/final/xacc/XcalCore.sv",
    },
    "calculus": {"rv32im.a": "build/final/library-rv32emu-software/libxcal.a"},
}


def read_control(name):
    with zipfile.ZipFile(ARCHIVE) as archive:
        return archive.read(name)


def public_control():
    control = json.loads(read_control("public.json"))
    corpus = (ROOT / "data/public_calculus.json").read_bytes()
    assert hashlib.sha256(corpus).hexdigest() == control["corpus_sha256"]
    return control


def original(archive):
    path = f"{REVISION}:xcal/results/release/{archive}.zip"
    return zipfile.ZipFile(io.BytesIO(subprocess.check_output(["git", "show", path], cwd=ROOT)))


def check_origin():
    """Optional cross-check against the original Git objects in a full clone."""
    for archive, members in MEMBERS.items():
        with original(archive) as z:
            for name, path in members.items():
                assert z.read(path) == read_control(name), name
            if archive == "performance":
                assert z.read("build/final/public-t4/software/public_cases.h") == read_control(
                    "public_cases.h"
                )
    print("CONTROL_ORIGIN_PASS", sum(map(len, MEMBERS.values())))


def extract_runner():
    """Materialize the pinned MSYS2 runner locally without executing it."""
    with original("applications") as z:
        runner = z.read("build/release/ecosystem-runner/xcal-rv32.exe")
    if hashlib.sha256(runner).hexdigest() != public_control()["runner_sha256"]:
        raise ValueError("Runner hash differs from the public control")
    destination = ROOT / "build/controls/xcal-rv32.exe"
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_bytes(runner)
    print(destination)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--extract-runner", action="store_true")
    options = parser.parse_args()
    check_origin()
    if options.extract_runner:
        extract_runner()
