#!/usr/bin/env python3
"""Give FLINT analytic primitives too, preserving every public corpus result."""
import argparse
import json
import os
from pathlib import Path
import subprocess

from benchmark_public import MANIFEST, ROOT, digest, execute, save


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--references", type=Path, required=True)
    parser.add_argument("--runner", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--bits", default="128,512")
    parser.add_argument("--tuning", type=Path, help="Reuse guard choices, rerun all measurements")
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.runner = args.runner.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    corpus = json.loads(MANIFEST.read_text())
    references = json.loads(args.references.read_text())
    if references["corpus_sha256"] != digest(MANIFEST):
        raise ValueError("Reference corpus changed")
    base = json.loads((args.base / "build.json").read_text())
    old = next(r for r in base["builds"] if r["method"] == "flint")
    source = ROOT / "tests/benchmark_public_analytic.c"
    program = args.output / "flint.elf"
    command = list(old["command"])
    command = [str(source) if Path(s).name == "benchmark_public.c" else s for s in command]
    command[command.index("-o") + 1] = str(program)
    command = [
        "-Wl,-Map," + str(args.output / "flint.map") if s.startswith("-Wl,-Map,") else s
        for s in command
    ]
    with (args.output / "build.log").open("w") as log:
        subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
    size_command = str(Path(command[0]).with_name(Path(command[0]).name.replace("gcc", "size")))
    sizes = list(
        map(
            int,
            subprocess.check_output([size_command, str(program)], text=True)
            .splitlines()[-1]
            .split()[:3],
        )
    )
    build = dict(
        platform=base["platform"],
        base_build_sha256=digest(args.base / "build.json"),
        sources={
            name: digest(ROOT / name)
            for name in (
                "tests/benchmark_public_analytic.c",
                "tests/benchmark_public.c",
                "tools/benchmark_analytic.py",
            )
        },
        generated_headers=base["generated_headers"],
        builds=[
            dict(
                method="flint",
                command=command,
                elf_sha256=digest(program),
                libraries=old["libraries"],
                size=dict(zip(("text", "data", "bss"), sizes)),
            )
        ],
    )
    save(args.output / "build.json", build)
    chosen = json.loads(args.tuning.read_text()) if args.tuning else None
    if chosen and chosen["corpus_sha256"] != digest(MANIFEST):
        raise ValueError("Analytic calibration belongs to a different corpus")
    supported = [
        i
        for i, case in enumerate(corpus["cases"])
        if "family" in case
        or case.get("callback")
        in (
            "f_sin",
            "f_atanderiv",
            "f_exp",
            "f_spike",
            "f_sin_plus_small",
            "f_factorial1000",
            "f_sin_cos_frac",
        )
    ]
    report = dict(
        complete=False,
        corpus_sha256=digest(MANIFEST),
        build_sha256=digest(args.output / "build.json"),
        runner_sha256=digest(args.runner),
        references=references["references"],
        case_indices=supported,
        selection="All six Genz families; affine sin/exp, reciprocal quadratic, even sech powers, odd/even Gaussian decomposition, incomplete gamma, and reflected trigonometric moments. Other cases retain the public quadrature baseline.",
        tuning=[],
        records=[],
    )
    for bits in map(int, args.bits.split(",")):
        for index in supported:
            ref = references["references"][f"{bits}_{index}"]
            candidates = []
            if chosen:
                calibration = chosen["tuning"] or [
                    r for r in chosen["records"] if r["repeats"] == 1
                ]
                candidates = [
                    r
                    for r in calibration
                    if r["bits"] == bits and r["index"] == index and r["valid"]
                ]
            if candidates:
                guard = min(candidates, key=lambda r: r["instructions"])["guard"]
            else:
                candidates = [
                    execute(args, corpus, build, index, bits, "flint", 1, guard, ref)
                    for guard in corpus["flint_guards"]
                ]
                report["tuning"].extend(candidates)
                valid = [r for r in candidates if r["valid"]]
                if not valid:
                    raise RuntimeError((index, bits, "No analytic guard met the output contract"))
                guard = min(valid, key=lambda r: r["instructions"])["guard"]
            for repeats in (1,) if base["platform"] == "mycpu" else (1, 3):
                row = execute(args, corpus, build, index, bits, "flint", repeats, guard, ref)
                report["records"].append(row)
                save(args.output / "results.json", report)
                if not row["valid"]:
                    raise RuntimeError((index, bits, repeats, "Analytic FLINT result failed"))
            print("ANALYTIC_FLINT_PASS", index, bits, guard, flush=True)
    report["complete"] = True
    save(args.output / "results.json", report)


if __name__ == "__main__":
    main()
