#!/usr/bin/env python3
"""Replace only T4's accumulator with the pinned public Polkadot datapath."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import time

from build_cpu import ROOT, PROJECT, digest, run, verify_core_receipt
from matrix_reference import solution, exact, bound_checks


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "solve", "physical", "all"))
    parser.add_argument("--model", type=Path, default=ROOT / "build/mycpu/final/xacc")
    parser.add_argument("--program", type=Path, default=ROOT / "build/release/library-custom1/xcal.elf")
    parser.add_argument("--output", type=Path, default=ROOT / "build/release/polkadot")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    public = ROOT / "benchmarks/polkadot"
    pin = json.loads((public / "manifest.json").read_text())
    for name, expected in pin["files"].items():
        if digest(public / name) != expected:
            raise ValueError("Public comparator source changed: " + name)
    original = args.model.resolve() / "XcalCore.sv"
    base = verify_core_receipt(json.loads((args.model / "build.json").read_text()))
    if digest(original) != base["rtl_sha256"]:
        raise ValueError("Base CPU RTL differs from its build")
    source = out / "XcalCore.sv"
    exe = out / ("core.exe" if os.name == "nt" else "core")
    report_path = out / "results.json"
    report = json.loads(report_path.read_text()) if report_path.exists() else dict(
        upstream=pin, base_cpu=base, unchanged_cpu=True, stages={},
        sources={p.relative_to(ROOT).as_posix(): digest(p) for p in
                 (public / "polkadot.v", public / "adapter.sv", PROJECT / "sim.cpp", Path(__file__))})
    if args.stage == "physical":
        report_path = out / "physical.json"

    def save():
        report_path.write_text(json.dumps(report, indent=2) + "\n")

    if args.stage in ("build", "all"):
        text, count = re.subn(r"module xc_acc_unit\b.*?\bendmodule", (public / "adapter.sv").read_text(),
                             original.read_text(), count=1, flags=re.S)
        if count != 1:
            raise ValueError("Expected exactly one accumulator module")
        source.write_text(text + "\n" + (public / "polkadot.v").read_text())
        model = out / "model"
        model.mkdir(exist_ok=True)
        # Upstream emits width warnings; retain their complete log. The CPU
        # and its driver are identical to the separately linted production model.
        commands = [[env.get("VERILATOR", "verilator_bin.exe" if os.name == "nt" else "verilator"),
                     "--cc", "--assert", "-Wno-fatal", "--top-module", "XcalCore", "--prefix", "Vcore",
                     "--Mdir", str(model), str(source)]]
        run(commands[-1], ROOT, out / "generate.log", env)
        include = Path(env["VERILATOR_ROOT"]) / "include"
        commands.append([env.get("CXX", "g++"), "-std=c++17", "-O3", "-pthread", "-DVL_TIME_CONTEXT",
                         "-I" + str(model), "-I" + str(include), "-I" + str(include / "vltstd"),
                         str(PROJECT / "sim.cpp"), *map(str, sorted(model.glob("*.cpp"))),
                         str(include / "verilated.cpp"), str(include / "verilated_threads.cpp"),
                         "-o", str(exe)])
        run(commands[-1], ROOT, out / "compile.log", env)
        report["stages"]["build"] = dict(commands=commands, rtl_sha256=digest(source), simulator_sha256=digest(exe))
        save()
        print("PUBLIC_T4_BUILT", flush=True)
    built = report["stages"]["build"]
    if digest(source) != built["rtl_sha256"] or digest(exe) != built["simulator_sha256"]:
        raise ValueError("Comparator changed after compilation")
    if args.stage in ("solve", "all"):
        matrix = ROOT / "build/sparse/1138_bus.xcsr"
        vector, output = out / "solution.mtx", out / "solve.out"
        command = [str(exe), str(args.program.resolve()), "+max_cycles=10000000000", "+output=" + str(output),
                   "solve", str(matrix), str(vector), "ic0", "1e-8"]
        started = time.monotonic()
        runtime_env = dict(env)
        compiler = Path(env.get("CXX", "g++"))
        if compiler.is_absolute():
            runtime_env["PATH"] = str(compiler.parent) + os.pathsep + env.get("PATH", "")
        run(command, ROOT, out / "solve.log", runtime_env)
        counters = re.search(r"CORE_RESULT exit=0 (.*)", (out / "solve.log").read_text())
        if not counters:
            raise ValueError("Target solve did not exit successfully")
        value = json.loads(output.read_text())
        _, residual, backward = exact(matrix.read_bytes(), solution(vector.read_bytes()))
        bound_checks(value, residual, backward)
        if not value["certificate_passed"]:
            raise ValueError("Complete solution failed the accuracy requirement")
        report["stages"]["solve"] = dict(command=command, result=value,
            counters={k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", counters[1])},
            host_seconds=time.monotonic()-started, all_row_rational_checks=True,
            input_sha256=digest(matrix), program_sha256=digest(args.program),
            solution_sha256=digest(vector), output_sha256=digest(output))
        save()
        print("PUBLIC_T4_SOLVED", report["stages"]["solve"]["counters"], flush=True)
    if args.stage in ("physical", "all"):
        wrapper = ROOT / "rtl/mycpu_physical_top.sv"
        netlist = out / "netlist.json"
        # The public datapath contains a 4288-bit parallel adder. Yosys's
        # default 4000-iteration parser cap also applies to its technology-map
        # templates, so raise only that elaboration limit, not a design width.
        script = ("verilog_defaults -add -unroll-limit 10000; read_slang --unroll-limit 10000 --top mycpu_physical_top " + source.as_posix() + " " + wrapper.as_posix() +
                  "; synth_ecp5 -top mycpu_physical_top -json " + netlist.as_posix() + "; check; stat")
        synthesis = [env.get("YOSYS", "yosys"), "-Q", "-T", "-p", script]
        run(synthesis, ROOT, out / "synthesis.log", env)
        physical = dict(device="LFE5U-85F", package="CABGA756", speed_grade=6, target_mhz=25,
                        boundary="Complete same T4; external RAM excluded; automatic pins.",
                        synthesis=synthesis, wrapper_sha256=digest(wrapper), netlist_sha256=digest(netlist), runs=[])
        report["stages"]["physical"] = physical
        save()
        print("PUBLIC_T4_MAPPED", flush=True)
        for seed in (1, 2, 3):
            raw, log = out / f"seed{seed}.json", out / f"seed{seed}.log"
            command = ["nextpnr-ecp5", "--85k", "--package", "CABGA756", "--speed", "6", "--json", str(netlist),
                       "--freq", "25", "--seed", str(seed), "--lpf-allow-unconstrained", "--report", str(raw),
                       "--detailed-timing-report"]
            with log.open("w") as stream:
                status = subprocess.run(command, cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
            metrics = json.loads(raw.read_text()) if raw.exists() else {}
            text = log.read_text()
            utilization = metrics.get("utilization") or {m[0]: dict(used=int(m[1]), available=int(m[2]))
                for m in re.findall(r"Info:\s+(\w+):\s+(\d+)/\s+(\d+)\s+\d+%", text)}
            physical["runs"].append(dict(seed=seed, command=command, exit_code=status.returncode,
                fmax=metrics.get("fmax", {}), utilization=utilization,
                errors=re.findall(r"^ERROR:.*$", text, re.M), log_sha256=digest(log)))
            save()
            print("PUBLIC_T4_ROUTED", seed, status.returncode, utilization.get("TRELLIS_COMB"), flush=True)


if __name__ == "__main__":
    main()
