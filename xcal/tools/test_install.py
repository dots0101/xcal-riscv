#!/usr/bin/env python3
"""Build a separate consumer using only the installed public Xcal package."""
import argparse
import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=ROOT / "build/ecosystem/package")
    parser.add_argument("--library-build", type=Path, default=ROOT / "build/library-host")
    args = parser.parse_args()
    build = args.build.resolve()
    build.mkdir(parents=True, exist_ok=True)
    prefix = build / "install"
    client = build / "consumer"
    client.mkdir(exist_ok=True)
    source = (ROOT / "examples/client.c").as_posix()
    (client / "CMakeLists.txt").write_text(
        "cmake_minimum_required(VERSION 3.20)\nproject(Consumer C)\n"
        'find_package(Xcal CONFIG REQUIRED)\nadd_executable(client "' + source + '")\n'
        "target_link_libraries(client PRIVATE Xcal::xcal)\n"
        'add_executable(calculus_client "'
        + (ROOT / "examples/calculus_client.c").as_posix()
        + '")\n'
        "target_link_libraries(calculus_client PRIVATE Xcal::xcal)\n"
        'add_executable(enclosed_client "'
        + (ROOT / "examples/enclosed_client.c").as_posix()
        + '")\n'
        "target_link_libraries(enclosed_client PRIVATE Xcal::xcal)\n"
        'add_executable(heat_pipeline "' + (ROOT / "examples/heat_pipeline.c").as_posix() + '")\n'
        "target_link_libraries(heat_pipeline PRIVATE Xcal::xcal)\n"
    )
    commands = [
        ["cmake", "--install", str(args.library_build.resolve()), "--prefix", str(prefix)],
        [
            "cmake",
            "-S",
            str(client),
            "-B",
            str(client / "build"),
            "-G",
            "Ninja",
            "-DCMAKE_PREFIX_PATH=" + str(prefix),
            "-DCMAKE_C_COMPILER=" + os.environ.get("CC", "gcc"),
        ],
        ["cmake", "--build", str(client / "build")],
    ]
    for i, cmd in enumerate(commands):
        r = subprocess.run(cmd, capture_output=True, text=True)
        (build / f"{i}.log").write_text(r.stdout + r.stderr)
        assert r.returncode == 0, r.stdout + r.stderr
    executable = client / "build" / ("client.exe" if os.name == "nt" else "client")
    r = subprocess.run([str(executable)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    calculus = client / "build" / ("calculus_client.exe" if os.name == "nt" else "calculus_client")
    broad = subprocess.run([str(calculus)], capture_output=True, text=True)
    assert broad.returncode == 0, broad.stdout + broad.stderr
    enclosed = client / "build" / ("enclosed_client.exe" if os.name == "nt" else "enclosed_client")
    precise = subprocess.run([str(enclosed)], capture_output=True, text=True)
    assert precise.returncode == 0, precise.stdout + precise.stderr
    heat = client / "build" / ("heat_pipeline.exe" if os.name == "nt" else "heat_pipeline")
    coupled = subprocess.run([str(heat)], capture_output=True, text=True)
    assert coupled.returncode == 0, coupled.stdout + coupled.stderr
    expected = {
        "xc_acc.h",
        "xc_math.h",
        "xcalculus.h",
        "xc_vector.h",
        "xc_sparse.h",
        "xc_verify.h",
        "xc_verify_adaptive.h",
        "xc_mp.h",
        "xc_expression.h",
        "xc_enclosure.h",
        "libbf.h",
    }
    assert {
        p.name for p in (prefix / "include/xcal").iterdir()
    } == expected, "Private or unimplemented headers leaked into the package"
    result = {
        "passed": True,
        "commands": commands,
        "client_stdout": r.stdout.strip(),
        "calculus_client_stdout": broad.stdout.strip(),
        "enclosed_client_stdout": precise.stdout.strip(),
        "heat_pipeline_stdout": coupled.stdout.strip(),
        "public_headers": sorted(expected),
        "sources": {
            p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
            for p in (
                "CMakeLists.txt",
                "examples/client.c",
                "examples/calculus_client.c",
                "examples/enclosed_client.c",
                "examples/heat_pipeline.c",
                "tools/test_install.py",
            )
        },
    }
    results = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    results.mkdir(parents=True, exist_ok=True)
    (results / "package.json").write_text(json.dumps(result, indent=2) + "\n")
    print("INSTALLED_PACKAGE_PASS", r.stdout.strip())


if __name__ == "__main__":
    main()
