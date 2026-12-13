#!/usr/bin/env python3
"""Rebuild measured clients and bind retained matrix solves to unchanged kernels."""
import hashlib
import json
import os
from pathlib import Path
import subprocess

from benchmark_public import loaded_image

ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def archive_members(raw):
    """Read the ordinary GNU ar format, including its long-name table."""
    assert raw[:8] == b"!<arch>\n"
    position, names, members = 8, b"", {}
    while position < len(raw):
        header = raw[position : position + 60]
        assert len(header) == 60 and header[58:] == b"`\n"
        length = int(header[48:58])
        name = header[:16].decode().strip()
        data = raw[position + 60 : position + 60 + length]
        assert len(data) == length
        position += 60 + length + length % 2
        if name == "//":
            names = data
        elif name != "/":
            if name.startswith("/"):
                name = names[int(name[1:]) :].split(b"/\n", 1)[0].decode()
            name = name.rstrip("/")
            assert name not in members
            members[name] = data
    return members


def main():
    output = ROOT / "build/final/binding"
    output.mkdir(exist_ok=True)
    report = dict(programs=[], matrix_kernels=[])
    for label, directory in (
        ("iss", "build/final/public-iss"),
        ("t4-software", "build/final/public-t4/software"),
        ("t4-xacc", "build/final/public-t4/xacc"),
    ):
        build = json.loads((ROOT / directory / "build.json").read_text())
        row = next(r for r in build["builds"] if r["method"] == "xcal")
        command = list(row["command"])
        program = output / (label + ".elf")
        command[command.index("-o") + 1] = str(program)
        command = [
            "-Wl,-Map," + str(output / (label + ".map")) if s.startswith("-Wl,-Map,") else s
            for s in command
        ]
        subprocess.run(command, cwd=ROOT, check=True)
        measured = ROOT / directory / "xcal.elf"
        assert digest(measured.read_bytes()) == row["elf_sha256"]
        assert loaded_image(program.read_bytes()) == loaded_image(measured.read_bytes()), label
        report["programs"].append(
            dict(
                measured=measured.relative_to(ROOT).as_posix(),
                rebuilt=program.relative_to(ROOT).as_posix(),
                measured_sha256=digest(measured.read_bytes()),
                rebuilt_sha256=digest(program.read_bytes()),
                command=command,
                identical_load_image=True,
            )
        )
    # The long full-solve replays use an earlier linked CLI. Their command
    # selects the exact sparse solver, never expression calculus or the
    # adaptive FMA verifier. Preserve the executed bytes, and compare all
    # numerical objects on that path instead of relabelling an old binary.
    kernels = ("xc_acc", "xc_sparse", "xc_verify", "xc_vector", "sqrt", "fabs")
    for backend in ("rv32emu-software", "mmio"):
        old = ROOT / f"build/release/library-{backend}/libxcal.a"
        current = ROOT / f"build/final/library-{backend}/libxcal.a"
        a, b = archive_members(old.read_bytes()), archive_members(current.read_bytes())
        selected = [
            k
            for k in a
            if k.split(".")[0] in kernels or k.split(".")[0] in ("xc_acc_mmio", "xc_mmio_backend")
        ]
        assert set(kernels) <= {k.split(".")[0] for k in selected}
        for name in selected:
            assert a[name] == b[name], (backend, name)
        report["matrix_kernels"].append(
            dict(
                measured=old.relative_to(ROOT).as_posix(),
                current=current.relative_to(ROOT).as_posix(),
                measured_sha256=digest(old.read_bytes()),
                current_sha256=digest(current.read_bytes()),
                identical_members={k: digest(a[k]) for k in selected},
                changed_members=[k for k in a if a[k] != b.get(k)],
            )
        )
    report["sources"] = {
        name: digest((ROOT / name).read_bytes())
        for name in (
            "examples/xcal_tool.c",
            "src/linalg/xc_sparse.c",
            "src/linalg/xc_verify.c",
            "src/reduction/xc_acc.c",
            "src/reduction/xc_acc_mmio.c",
            "src/reduction/xc_mmio_backend.c",
            "src/internal/xc_reduction_internal.h",
            "src/internal/xc_sparse_internal.h",
        )
    }
    (output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("CURRENT_BUILD_BINDING_PASS", len(report["programs"]), len(report["matrix_kernels"]))


if __name__ == "__main__":
    main()
