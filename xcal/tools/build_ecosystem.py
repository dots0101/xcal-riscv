#!/usr/bin/env python3
"""Build the selected course peripheral and an unmodified rv32emu + RTL runner.

Use the same C/C++ toolchain for rv32emu and this executable. On Windows,
MSYS2 GCC provides the POSIX runtime needed by the upstream build.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
from ecosystem_isa import ISAS

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build/ecosystem"
PIN = "6acb1ae6eae2ea73450e20b3e6a05408646d6716"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(cmd, cwd, log):
    with log.open("w") as f:
        result = subprocess.run(list(map(str, cmd)), cwd=cwd, stdout=f, stderr=subprocess.STDOUT)
    if result.returncode:
        raise RuntimeError(f"Command failed ({result.returncode}); see {log}")


def chisel(module):
    source = ROOT / "integrations/mycpu"
    project = BUILD / "mycpu"
    for name in (
        "project/build.properties",
        "vendor/Axi4Lite.scala",
        "src/main/scala/xcal/XaccPeripheral.scala",
    ):
        dest = project / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        text = (source / name).read_text().replace("xc_acc_unit.sv", module + ".sv")
        dest.write_text(text)
    resources = project / "src/main/resources"
    resources.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "rtl" / (module + ".sv"), resources / (module + ".sv"))
    (resources / "xc_acc_axi.sv").write_text(
        (ROOT / "rtl/xc_acc_axi.sv")
        .read_text()
        .replace("xc_acc_unit accumulator(", module + " accumulator(")
    )
    # Preserve the published builds; all variants use the same port wiring and
    # original course bundle. The selected unit uses its tested parallel multiplier.
    text = (source / "build.sbt").read_text().split("Compile / resourceGenerators")[0]
    (project / "build.sbt").write_text(text)
    cmd = [
        os.environ.get("JAVA", "java"),
        "-Xmx2G",
        "-XX:ActiveProcessorCount=4",
        "-Dsbt.server.autostart=false",
        "-Dsbt.supershell=false",
    ]
    for var, prop in [
        ("SBT_GLOBAL", "sbt.global.base"),
        ("SBT_BOOT", "sbt.boot.directory"),
        ("SBT_IVY", "sbt.ivy.home"),
    ]:
        if os.environ.get(var):
            cmd += ["-D" + prop + "=" + os.environ[var]]
    if os.environ.get("SBT_REPOSITORIES"):
        cmd += [
            "-Dsbt.override.build.repos=true",
            "-Dsbt.repository.config=" + os.environ["SBT_REPOSITORIES"],
        ]
    cmd = cmd + ["-jar", os.environ["SBT_LAUNCH"]] if os.environ.get("SBT_LAUNCH") else ["sbt"]
    run(cmd + ["runMain xcal.Elaborate"], project, BUILD / "chisel.log")
    run(
        [
            os.environ.get("FIRTOOL", "firtool"),
            "build/XaccPeripheral.fir",
            "--split-verilog",
            "-o",
            "build/generated",
        ],
        project,
        BUILD / "firtool.log",
    )
    return project / "build/generated"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--rv32emu", type=Path, required=True)
    p.add_argument("--skip-chisel", action="store_true")
    p.add_argument("--accumulator", choices=("v13",), default="v13")
    p.add_argument("--isa", choices=ISAS, default="rv32im")
    a = p.parse_args()
    module = "xc_acc_" + a.accumulator + "_unit"
    upstream = a.rv32emu.resolve()
    assert (
        subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=upstream, text=True).strip()
        == PIN
    )
    assert not subprocess.check_output(
        ["git", "diff", "--name-only", "HEAD"], cwd=upstream, text=True
    ).strip(), "Upstream tracked sources must be unmodified"
    BUILD.mkdir(parents=True, exist_ok=True)
    generated = BUILD / "mycpu/build/generated" if a.skip_chisel else chisel(module)
    model = BUILD / "model"
    model.mkdir(exist_ok=True)
    sources = [generated / p for p in (module + ".sv", "xc_acc_axi.sv", "XaccPeripheral.sv")]
    sources += [ROOT / "tests/xc_acc_chisel_test.sv"]
    tool = os.environ.get("VERILATOR", "verilator_bin.exe" if os.name == "nt" else "verilator")
    # The parallel parameter removes serial partial-product registers. Keep
    # other lint warnings fatal, but permit signals unused by that parameter.
    lint = ["-Wno-EOFNEWLINE", "-Wno-UNUSEDSIGNAL"]
    run(
        [
            tool,
            "--cc",
            "-Wall",
            *lint,
            "--top-module",
            "xc_acc_chisel_test",
            "--prefix",
            "Vaxi",
            "--Mdir",
            model,
            *sources,
        ],
        ROOT,
        BUILD / "verilator.log",
    )
    # Obtain the *effective* upstream flags through its Makefile, including
    # feature overrides; using rv32emu_config.h alone loses those overrides.
    makefile = BUILD / "runner.mk"
    runner = ROOT / "integrations/rv32emu/runner.c"
    obj = BUILD / "runner.o"

    def posix(path):
        path = Path(path).resolve().as_posix()
        return "/" + path[0].lower() + path[2:] if os.name == "nt" else path

    makefile.write_text(
        "xcal-runner-object: library\n\t$(CC) $(CFLAGS) -c "
        + posix(runner)
        + " -o "
        + posix(obj)
        + "\n"
    )
    makeargs = [
        "make",
        "-j4",
        "-f",
        "Makefile",
        "-f",
        posix(makefile),
        "CONFIG_EXT_F=" + ("y" if a.isa == "rv32imfd" else "n"),
        "CONFIG_EXT_D=" + ("y" if a.isa == "rv32imfd" else "n"),
        "CONFIG_GDBSTUB=y",
        "CONFIG_JIT=n",
        "CONFIG_LTO=n",
        "CONFIG_OPTIMIZE_SIZE=n",
        "CONFIG_OPTIMIZE_LEVEL=3",
        "xcal-runner-object",
    ]
    if os.name == "nt":
        import shlex

        makeargs = [
            os.environ.get("MSYS_BASH", r"C:\msys64\usr\bin\bash.exe"),
            "-c",
            "export PATH=/usr/bin:$PATH\n" + shlex.join(makeargs),
        ]
    run(makeargs, upstream, BUILD / "runner-build.log")
    include = Path(os.environ["VERILATOR_ROOT"]) / "include"
    exe = BUILD / ("xcal-rv32.exe" if os.name == "nt" else "xcal-rv32")
    cpp = [
        os.environ.get("ECOSYSTEM_CXX", "g++"),
        "-std=gnu++17",
        "-O3",
        "-pthread",
        "-I" + str(model),
        "-I" + str(include),
        "-I" + str(include / "vltstd"),
        ROOT / "integrations/rv32emu/bus.cpp",
        *sorted(model.glob("*.cpp")),
        include / "verilated.cpp",
        include / "verilated_threads.cpp",
        obj,
        upstream / "build/librv32emu.a",
        *([upstream / "build/softfloat/softfloat.a"] if a.isa == "rv32imfd" else []),
        upstream / "build/mini-gdbstub/libgdbstub.a",
        "-lm",
        "-o",
        exe,
    ]
    if os.name == "nt":
        cpp.insert(1, "-Wl,--wrap=mmap")
    run(cpp, ROOT, BUILD / "link.log")
    inputs = sources + [
        runner,
        ROOT / "integrations/rv32emu/bus.cpp",
        Path(__file__),
        ROOT / "tools/ecosystem_isa.py",
        ROOT / "rtl" / (module + ".sv"),
        ROOT / "rtl/xc_acc_axi.sv",
        ROOT / "integrations/mycpu/vendor/Axi4Lite.scala",
        ROOT / "integrations/mycpu/src/main/scala/xcal/XaccPeripheral.scala",
    ]
    receipt = {
        "upstream": "sysprog21/rv32emu",
        "commit": PIN,
        "upstream_modified": False,
        "accumulator": a.accumulator,
        "isa": a.isa,
        "upstream_effective_config": (upstream / "build/.effective-config").read_text(),
        "softfloat_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=upstream / "src/softfloat", text=True
        ).strip(),
        "sources": {x.relative_to(ROOT).as_posix(): sha(x) for x in inputs},
        "executable_sha256": sha(exe),
        "link_command": list(map(str, cpp)),
        "measurement": "ISA execution and actual peripheral RTL clocks; not a timed CPU model",
        "verilator": subprocess.check_output([tool, "--version"], text=True).strip(),
    }
    out = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))
    out.mkdir(exist_ok=True)
    (out / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
    print("ECOSYSTEM_BUILT", exe, flush=True)


if __name__ == "__main__":
    main()
