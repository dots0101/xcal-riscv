#!/usr/bin/env python3
"""Run the public corpus through FLINT/T4, Xcal/T4 and Xcal/T4+XACC."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
from types import SimpleNamespace

from benchmark_public import MANIFEST, ROOT, build, digest, execute, loaded_image, save
from build_cpu import verify_core_receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--models", type=Path, default=ROOT / "build/mycpu/final")
    parser.add_argument("--libraries", type=Path, default=ROOT / "build/release")
    parser.add_argument(
        "--tuning",
        type=Path,
        required=True,
        help="Independent prior FLINT guard search; choices only, no reused timing",
    )
    parser.add_argument("--flint-prefix", type=Path, required=True)
    parser.add_argument("--flint-source", type=Path, required=True)
    parser.add_argument("--cc", default=os.environ.get("RISCV_CC"))
    parser.add_argument("--bits", default="128")
    parser.add_argument("--timeout", type=int, default=43200)
    parser.add_argument("--cases", help="Comma-separated corpus indices, default every case")
    parser.add_argument(
        "--reuse-flint",
        type=Path,
        help="Retain comparator traces only for an identical CPU and rebuilt load image",
    )
    parser.add_argument("--output", type=Path, default=ROOT / "build/public-mycpu")
    args = parser.parse_args()
    args.output = args.output.resolve()
    args.output.mkdir(parents=True, exist_ok=True)
    corpus = json.loads(MANIFEST.read_text())
    corpus["timeout_seconds"] = args.timeout
    prior = json.loads(args.tuning.read_text())
    if prior["corpus_sha256"] != digest(MANIFEST):
        raise ValueError("FLINT calibration belongs to a different corpus")
    selected = (
        list(range(len(corpus["cases"])))
        if not args.cases
        else list(map(int, args.cases.split(",")))
    )
    bits_list = list(map(int, args.bits.split(",")))
    path = args.output / "results.json"
    report = (
        json.loads(path.read_text())
        if path.exists()
        else dict(
            complete=False,
            corpus_sha256=digest(MANIFEST),
            tuning_sha256=digest(args.tuning),
            case_indices=selected,
            bits=bits_list,
            repeats=1,
            tuning_policy="Fastest valid retired-instruction FLINT calibration; rerun on T4, tuning excluded.",
            references=prior["references"],
            configurations={},
            records=[],
        )
    )
    if (
        report["case_indices"] != selected
        or report["bits"] != bits_list
        or report["tuning_sha256"] != digest(args.tuning)
    ):
        raise ValueError("Use a new output directory after changing the experiment")
    built = {}
    reused = {}
    for backend, configuration in (("software", "software"), ("custom1", "xacc")):
        model = args.models.resolve() / configuration
        receipt = verify_core_receipt(json.loads((model / "build.json").read_text()))
        runner = model / ("core.exe" if os.name == "nt" else "core")
        if digest(runner) != receipt["executable_sha256"]:
            raise ValueError("Simulator differs from its build receipt")
        directory = args.output / configuration
        options = SimpleNamespace(
            output=directory,
            platform="mycpu",
            cc=args.cc,
            size=None,
            flint_prefix=args.flint_prefix,
            flint_source=args.flint_source,
            flint_without_lll=True,
            xcal_library=args.libraries / f"library-{backend}/libxcal.a",
            runner=runner,
        )
        if not (directory / "build.json").exists():
            build(options, corpus)
        metadata = json.loads((directory / "build.json").read_text())
        if configuration == "software" and args.reuse_flint:
            old = args.reuse_flint.resolve()
            previous = json.loads((old / "results.json").read_text())
            old_build = json.loads((old / "software/build.json").read_text())
            if (
                previous["corpus_sha256"] != digest(MANIFEST)
                or previous["tuning_sha256"] != digest(args.tuning)
                or previous["configurations"]["software"]["cpu"] != receipt
                or previous["configurations"]["software"]["build_sha256"]
                != digest(old / "software/build.json")
            ):
                raise ValueError("Comparator corpus, calibration, CPU or receipt changed")
            before = next(r for r in old_build["builds"] if r["method"] == "flint")
            current = next(r for r in metadata["builds"] if r["method"] == "flint")
            if (
                digest(old / "software/flint.elf") != before["elf_sha256"]
                or before["libraries"] != current["libraries"]
                or old_build["generated_headers"] != metadata["generated_headers"]
                or loaded_image((old / "software/flint.elf").read_bytes())
                != loaded_image((directory / "flint.elf").read_bytes())
            ):
                raise ValueError("Comparator libraries, callbacks or executable load image changed")
            shutil.copyfile(old / "software/flint.elf", directory / "flint.elf")
            metadata["builds"] = [
                before if r["method"] == "flint" else r for r in metadata["builds"]
            ]
            save(directory / "build.json", metadata)
            shutil.copyfile(old / "results.json", args.output / "comparator_results.json")
            shutil.copyfile(old / "software/build.json", args.output / "comparator_build.json")
            report["comparator_reuse"] = dict(
                results_sha256=digest(args.output / "comparator_results.json"),
                build_sha256=digest(args.output / "comparator_build.json"),
                identical_load_image=True,
            )
            for row in previous["records"]:
                if row["layer"] != "flint" or not row["valid"]:
                    continue
                if row["executable_sha256"] != before["elf_sha256"]:
                    raise ValueError("Comparator trace belongs to another executable")
                reused[row["index"], row["bits"]] = row
                for key in ("stdout", "stderr"):
                    if Path(row[key]).name != row[key]:
                        raise ValueError("Trace must be a direct child file")
                    shutil.copyfile(old / "software" / row[key], directory / row[key])
        xcal_build = next(r for r in metadata["builds"] if r["method"] == "xcal")
        if digest(options.xcal_library) != xcal_build["libraries"]["libxcal.a"]:
            raise ValueError("Library changed; use a new output directory")
        identity = dict(build_sha256=digest(directory / "build.json"), cpu=receipt)
        if (
            configuration in report["configurations"]
            and report["configurations"][configuration] != identity
        ):
            raise ValueError("Measured build changed")
        report["configurations"][configuration] = identity
        built[configuration] = (options, metadata)
    report["records"] = [row for row in report["records"] if row["valid"]]
    save(path, report)

    def measure(index, bits, label, configuration, method, calibration, reference):
        options, metadata = built[configuration]
        row = reused.get((index, bits)) if label == "flint" else None
        if row is None:
            row = execute(
                options,
                corpus,
                metadata,
                index,
                bits,
                method,
                1,
                calibration["guard"] if method == "flint" else 16,
                reference,
                calibration["goal"] if method == "flint" else 2,
            )
        row.update(layer=label, configuration=configuration)
        return row

    jobs = []
    # Simulators have independent memory and files. Target cycles are independent
    # of host scheduling; serialize report writes in the parent below.
    with ThreadPoolExecutor(max_workers=2) as pool:
        for bits in bits_list:
            for index in selected:
                reference = prior["references"][f"{bits}_{index}"]
                choices = [
                    r
                    for r in prior["tuning"]
                    if r["index"] == index and r["bits"] == bits and r["valid"]
                ]
                calibration = min(choices, key=lambda r: r["instructions"])
                for label, configuration, method in (
                    ("flint", "software", "flint"),
                    ("software", "software", "xcal"),
                    ("xacc", "xacc", "xcal"),
                ):
                    if any(
                        r["index"] == index and r["bits"] == bits and r["layer"] == label
                        for r in report["records"]
                    ):
                        continue
                    jobs.append(
                        pool.submit(
                            measure,
                            index,
                            bits,
                            label,
                            configuration,
                            method,
                            calibration,
                            reference,
                        )
                    )
        for job in jobs:
            try:
                row = job.result()
            except Exception:
                for pending in jobs:
                    pending.cancel()
                raise
            report["records"].append(row)
            save(path, report)
            if not row["valid"]:
                for pending in jobs:
                    pending.cancel()
                raise RuntimeError(
                    f"Public T4 case failed: {row['index']}, {row['bits']}, {row['layer']}"
                )
            print(
                "PUBLIC_MYCPU_PASS",
                row["index"],
                row["bits"],
                row["layer"],
                row["cycles"],
                flush=True,
            )
    report["complete"] = len(report["records"]) == 3 * len(selected) * len(bits_list)
    save(path, report)


if __name__ == "__main__":
    main()
