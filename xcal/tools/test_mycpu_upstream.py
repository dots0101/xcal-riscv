#!/usr/bin/env python3
"""Reconstruct the completed MyCPU baseline and run the unchanged upstream tests."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess

from build_cpu import ROOT, PROJECT, digest, sbt_command


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mycpu", type=Path, required=True, help="Fresh pinned MyCPU checkout")
    parser.add_argument("--bootcamp", type=Path, required=True, help="Fresh pinned bootcamp checkout")
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "build/upstream-tests")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((PROJECT / "sources.json").read_text())
    checkouts = {"mycpu-upstream": args.mycpu.resolve(), "mycpu-bootcamp": args.bootcamp.resolve()}
    for name, repo in checkouts.items():
        head = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=repo, text=True).strip()
        changed = subprocess.check_output(["git", "status", "--porcelain"], cwd=repo, text=True)
        if head != manifest["upstreams"][name] or changed.strip():
            raise ValueError("Use a fresh checkout of the pinned revision: " + name)
        patch = PROJECT / "tests" / (name + ".patch")
        if digest(patch) != manifest["reconstruction"][patch.name]:
            raise ValueError("Baseline reconstruction changed")
        subprocess.run(["git", "apply", "--check", str(patch)], cwd=repo, check=True)
        subprocess.run(["git", "apply", str(patch)], cwd=repo, check=True)
    target = args.mycpu.resolve() / "4-pipeline/src"
    for name in ("XaccUnit.scala", "XcalCore.scala"):
        shutil.copyfile(PROJECT / "src/main/scala/mycpu/pipeline" / name,
                        target / "main/scala/mycpu/pipeline" / name)
    resources = target / "main/resources"
    resources.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "rtl/xc_acc_unit.sv", resources / "xc_acc_unit.sv")
    shutil.copyfile(PROJECT / "tests/XaccSpec.scala", target / "test/scala/mycpu/pipeline/XaccSpec.scala")
    env = dict(os.environ, BOOTCAMP_DIR=checkouts["mycpu-bootcamp"].as_posix(), OBJCACHE="")
    if env.get("FIRTOOL"):
        env["CHISEL_FIRTOOL_PATH"] = str(Path(env["FIRTOOL"]).parent)
    report = dict(prepared=True, upstreams=manifest["upstreams"],
                  reconstruction=manifest["reconstruction"], sources={}, commands=[])
    for name, repo in checkouts.items():
        for file in sorted(repo.rglob("*.scala")):
            if "target" not in file.relative_to(repo).parts:
                report["sources"][name + "/" + file.relative_to(repo).as_posix()] = digest(file)
    if not args.prepare_only:
        # These are public C fixtures; no graded quiz or parameterized report is built.
        for arch in ("rv32i_zicsr", "rv32im_zicsr"):
            command = ["make", "-C", "software", "PLATFORM=mycpu", "ARCH=" + arch,
                       "jit", "quicksort", "sb", "strings", "ecall", "irqtrap"]
            if env.get("RISCV_CC"):
                command.append("CROSS=" + env["RISCV_CC"].removesuffix("gcc.exe").removesuffix("gcc"))
            subprocess.run(command, cwd=args.mycpu, env=env, check=True)
            report["commands"].append(command)
        command = sbt_command() + [
            "singleCycle/testOnly mycpu.singlecycle.T1FetchSpec mycpu.singlecycle.T1DecodeSpec mycpu.singlecycle.T1ExecuteSpec mycpu.singlecycle.T1MemoryAccessSpec",
            "rv32im/testOnly mycpu.rv32im.MulSpec mycpu.rv32im.DivSpec mycpu.rv32im.T2ExecuteSpec",
            "csrTrap/testOnly mycpu.csrtrap.HandlerPathSpec mycpu.csrtrap.CsrSpec mycpu.csrtrap.CounterSpec mycpu.csrtrap.ClintSpec",
            "pipeline/testOnly mycpu.pipeline.CoSimSpec mycpu.pipeline.LatencySpec mycpu.pipeline.XaccSpec"]
        report["commands"].append(command)
        with (args.output / "tests.log").open("w") as log:
            subprocess.run(command, cwd=args.mycpu, env=env, stdout=log, stderr=subprocess.STDOUT, check=True)
        report["passed"] = True
        report["log_sha256"] = digest(args.output / "tests.log")
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("MYCPU_UPSTREAM_PREPARED" if args.prepare_only else "MYCPU_UPSTREAM_TESTS_PASS", flush=True)


if __name__ == "__main__":
    main()
