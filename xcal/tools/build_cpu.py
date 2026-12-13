#!/usr/bin/env python3
"""Build MyCPU T4, with or without the native XACC execution unit."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[1]
PROJECT = ROOT / "integrations/mycpu"


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def source_hashes():
    paths = [PROJECT / "build.sbt", PROJECT / "project/build.properties", PROJECT / "project/plugins.sbt",
             PROJECT / "sim.cpp", ROOT / "rtl/xc_acc_unit.sv", ROOT / "rtl/xc_acc_axi.sv",
             PROJECT / "vendor/Axi4Lite.scala"]
    paths += sorted((PROJECT / "src/main/scala").rglob("*.scala"))
    return {p.relative_to(ROOT).as_posix(): digest(p) for p in paths}


def verify_core_receipt(receipt):
    if receipt["configuration"] not in ("software", "xacc") or receipt["sources"] != source_hashes():
        raise ValueError("MyCPU build receipt differs from current sources")
    return receipt


def sbt_command():
    if not os.environ.get("SBT_LAUNCH"):
        return ["sbt"]
    command = [os.environ.get("JAVA", "java"), "-Xmx4G", "-XX:ActiveProcessorCount=4",
               "-Dsbt.server.autostart=false", "-Dsbt.supershell=false"]
    for variable, property in (("SBT_GLOBAL", "sbt.global.base"), ("SBT_BOOT", "sbt.boot.directory"),
                               ("SBT_IVY", "sbt.ivy.home")):
        if variable in os.environ:
            command.append(f"-D{property}={os.environ[variable]}")
    if os.environ.get("SBT_REPOSITORIES"):
        command += ["-Dsbt.override.build.repos=true",
                    "-Dsbt.repository.config=" + os.environ["SBT_REPOSITORIES"]]
    return command + ["-jar", os.environ["SBT_LAUNCH"]]


def run(command, directory, log, env):
    with log.open("w") as stream:
        status = subprocess.run(command, cwd=directory, env=env, stdout=stream, stderr=subprocess.STDOUT)
    if status.returncode:
        raise RuntimeError(f"Build failed; see {log}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--configuration", choices=("software", "xacc", "both"), default="both")
    parser.add_argument("--output", type=Path, default=ROOT / "build/mycpu")
    args = parser.parse_args()
    configurations = ("software", "xacc") if args.configuration == "both" else (args.configuration,)
    env = dict(os.environ)
    if env.get("FIRTOOL"):
        env["CHISEL_FIRTOOL_PATH"] = str(Path(env["FIRTOOL"]).parent)
    include = Path(env["VERILATOR_ROOT"]) / "include"
    for configuration in configurations:
        output = args.output.resolve() / configuration
        model = output / "model"
        model.mkdir(parents=True, exist_ok=True)
        commands = []
        commands.append(sbt_command() + [f'runMain mycpu.pipeline.EmitXcal "{output.as_posix()}" {configuration}'])
        run(commands[-1], PROJECT, output / "elaborate.log", env)
        # Verilator may emit fewer translation units after an HDL edit.
        for path in model.glob("Vcore*"):
            if path.suffix in (".cpp", ".h"):
                path.unlink()
        commands.append([env.get("VERILATOR", "verilator_bin.exe" if os.name == "nt" else "verilator"),
                         "--cc", "--assert", "--top-module", "XcalCore", "--prefix", "Vcore",
                         "--Mdir", str(model), str(output / "XcalCore.sv")])
        run(commands[-1], ROOT, output / "generate.log", env)
        executable = output / ("core.exe" if os.name == "nt" else "core")
        commands.append([env.get("CXX", "g++"), "-std=c++17", "-O3", "-pthread", "-DVL_TIME_CONTEXT",
                         "-I" + str(model), "-I" + str(include), "-I" + str(include / "vltstd"),
                         str(PROJECT / "sim.cpp"), *map(str, sorted(model.glob("*.cpp"))),
                         str(include / "verilated.cpp"), str(include / "verilated_threads.cpp"),
                         "-o", str(executable)])
        run(commands[-1], ROOT, output / "compile.log", env)
        receipt = dict(configuration=configuration, sources=source_hashes(), commands=commands,
                       rtl_sha256=digest(output / "XcalCore.sv"), executable_sha256=digest(executable),
                       builder_sha256=digest(__file__))
        (output / "build.json").write_text(json.dumps(receipt, indent=2) + "\n")
        print("MYCPU_BUILT", configuration, executable, flush=True)


if __name__ == "__main__":
    main()
