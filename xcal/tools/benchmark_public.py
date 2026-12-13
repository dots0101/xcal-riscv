#!/usr/bin/env python3
"""Run the fixed public Genz/FLINT corpus on native RV32IM libraries."""
import argparse
from fractions import Fraction
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time

from benchmark_calculus import ROOT, build as build_libraries, digest

MANIFEST = ROOT / "data/public_calculus.json"


def save(path, value):
    path.write_bytes((json.dumps(value, indent=2) + "\n").encode())


def build(args, corpus):
    args.output.mkdir(parents=True, exist_ok=True)
    source = args.flint_source.read_bytes()
    if hashlib.sha256(source).hexdigest() != corpus["flint_source_sha256"]:
        raise ValueError("FLINT example source differs from the fixed corpus")
    functions = []
    text = source.decode()
    for case in corpus["cases"]:
        if "callback" not in case:
            continue
        start = text.index("int\n" + case["callback"] + "(")
        end = text.index("\n}", start) + 2
        functions.append(text[start:end])
    (args.output / "public_flint_callbacks.h").write_bytes(
        (
            "/* Public-domain FLINT examples, Fredrik Johansson. Unmodified callbacks. */\n"
            + "\n\n".join(functions)
            + "\n"
        ).encode()
    )
    rows = ["static const problem problems[] = {"]
    for case in corpus["cases"]:
        pieces = case["pieces"]
        row = [
            str(case.get("family", 0)),
            str(case.get("c", 0)),
            str(case.get("factor", 1)),
            str(len(pieces)),
            json.dumps(case.get("w", "0")),
        ]
        for key in ("expression", "a", "b"):
            row.append("{" + ",".join(json.dumps(p[key]) for p in pieces) + "}")
        rows += [
            "    {" + ", ".join(row),
            "#ifdef USE_FLINT",
            "     , " + case.get("callback", "NULL"),
            "#endif",
            "    },",
        ]
    rows += ["};"]
    (args.output / "public_cases.h").write_bytes(("\n".join(rows) + "\n").encode())
    args.source = ROOT / "tests/benchmark_public.c"
    build_libraries(args)
    report = json.loads((args.output / "build.json").read_text())
    report["corpus_sha256"] = digest(MANIFEST)
    report["generated_headers"] = {p.name: digest(p) for p in args.output.glob("*.h")}
    save(args.output / "build.json", report)


def loaded_image(raw):
    """Only loadable bytes and ELF entry/segment metadata affect target execution."""
    if raw[:7] != b"\x7fELF\x01\x01\x01":
        raise ValueError("Expected little-endian ELF32")
    header = struct.unpack_from("<16sHHIIIIIHHHHHH", raw)
    if header[2] != 243 or header[9] != 32:
        raise ValueError("Expected RV32 program headers")
    segments = []
    for i in range(header[10]):
        kind, offset, va, pa, size, memory, flags, alignment = struct.unpack_from(
            "<8I", raw, header[5] + i * header[9]
        )
        if kind == 1:
            if size > memory or offset + size > len(raw):
                raise ValueError("Invalid ELF segment")
            segments.append((va, pa, memory, flags, alignment, raw[offset : offset + size]))
    return header[4], header[7], segments


def reuse_flint(args, corpus):
    """Retain measured comparator executions only after reproducing their load image."""
    old, out = args.reuse_flint.resolve(), args.output
    if old == out or (out / "results.json").exists():
        raise ValueError("Comparator reuse requires a fresh output directory")
    original = json.loads((old / "build.json").read_text())
    prior = json.loads((old / "results.json").read_text())
    built = json.loads((out / "build.json").read_text())
    inputs = (
        "tests/benchmark_public.c",
        "tests/flint_unused_lll.c",
        "integrations/rv32emu/start.S",
        "integrations/rv32emu/syscalls.c",
        "integrations/rv32emu/linker.ld",
    )
    if prior["build_sha256"] != digest(old / "build.json"):
        raise ValueError("Comparator receipt changed")
    if prior["corpus_sha256"] != digest(MANIFEST) or prior["runner_sha256"] != digest(args.runner):
        raise ValueError("Comparator corpus or emulator differs")
    if any(original["sources"][name] != built["sources"][name] for name in inputs):
        raise ValueError("Comparator source inputs differ")
    if (
        original["compiler"] != built["compiler"]
        or original["generated_headers"] != built["generated_headers"]
    ):
        raise ValueError("Comparator compiler or generated callbacks differ")
    previous = next(row for row in original["builds"] if row["method"] == "flint")
    current = next(row for row in built["builds"] if row["method"] == "flint")
    if previous["libraries"] != current["libraries"] or previous["size"] != current["size"]:
        raise ValueError("Comparator linked libraries differ")
    if digest(old / "flint.elf") != previous["elf_sha256"]:
        raise ValueError("Comparator executable changed")
    if loaded_image((old / "flint.elf").read_bytes()) != loaded_image(
        (out / "flint.elf").read_bytes()
    ):
        raise ValueError("Rebuilt comparator has different executable load segments")
    for source, destination in (
        ("build.json", "comparator_build.json"),
        ("xcal_sources.zip", "comparator_sources.zip"),
        ("results.json", "comparator_results.json"),
        ("flint.elf", "flint.elf"),
    ):
        shutil.copyfile(old / source, out / destination)
    built["builds"] = [previous if row["method"] == "flint" else row for row in built["builds"]]
    built["retained_flint_build_sha256"] = digest(out / "comparator_build.json")
    built["retained_flint_inputs"] = list(inputs)
    save(out / "build.json", built)
    rows = [row for row in prior["records"] if row["method"] == "flint"]
    for row in prior["tuning"] + rows:
        for key in ("stdout", "stderr"):
            name = row[key]
            if Path(name).name != name:
                raise ValueError("Comparator trace must be a direct child file")
            shutil.copyfile(old / name, out / name)
    report = dict(
        complete=False,
        corpus_sha256=digest(MANIFEST),
        build_sha256=digest(out / "build.json"),
        runner_sha256=digest(args.runner),
        references=prior["references"],
        tuning=prior["tuning"],
        records=rows,
        comparisons=[],
        retained_flint_results_sha256=digest(out / "comparator_results.json"),
    )
    save(out / "results.json", report)
    print("REUSED_IDENTICAL_FLINT", len(prior["tuning"]), len(rows), flush=True)


def reference(case, bits):
    from flint import acb, arb, ctx

    ctx.prec = bits + 192
    if "family" in case:
        c, w = arb(case["c"]), arb(case["w"])
        f = case["family"]
        if f == 1:
            phase = 2 * arb.pi() * w
            answer = ((phase + c).sin() - phase.sin()) / c
        elif f == 2:
            answer = c * ((c * (1 - w)).atan() + (c * w).atan())
        elif f == 3:
            answer = 1 / (1 + c)
        elif f == 4:
            answer = arb.pi().sqrt() * ((c * (1 - w)).erf() + (c * w).erf()) / (2 * c)
        elif f == 5:
            answer = (2 - (-c * w).exp() - (-c * (1 - w)).exp()) / c
        else:
            answer = (c * w).expm1() / c
    else:
        i = case["upstream_id"]
        if i == 0:
            answer = 1 - arb(100).cos()
        elif i == 1:
            answer = arb.pi()
        elif i == 10:
            answer = arb(1001).gamma() - arb(10000).gamma_upper(1001)
        elif i == 12:
            answer = arb(-200).exp() * arb.pi().sqrt() * arb(10).erf()
        elif i == 13:
            answer = arb(-1010).exp() - arb(-1020).exp()
        elif i == 15:
            answer = arb(0)
            for scale, shift, power in ((10, "0.2", 2), (100, "0.4", 4), (1000, "0.6", 6)):

                def primitive(x):
                    t = (scale * (x - arb(shift))).tanh()
                    return (
                        t
                        if power == 2
                        else t - t**3 / 3 if power == 4 else t - 2 * t**3 / 3 + t**5 / 5
                    )

                answer += (primitive(arb(1)) - primitive(arb(0))) / scale
        elif i == 31:
            answer = arb.pi() ** 2 / 4
        else:

            def callback(x, analytic):
                if i == 4:
                    return (x + x.exp()).sin()
                base = acb(1) / 1000 + (1 - x) ** 2
                return base.pow(acb("-1.5"), analytic=analytic).sin()

            answer = acb.integral(
                callback,
                0,
                8 if i == 4 else 3,
                rel_tol=arb(2) ** (-bits - 128),
                abs_tol=0,
                eval_limit=2000000,
                depth_limit=4096,
                use_heap=True,
            ).real
    if not answer.is_finite():
        raise ValueError("reference did not converge: " + case["id"])
    lo, hi = answer.lower().fmpq(), answer.upper().fmpq()
    return str(lo), str(hi)


def execute(args, corpus, built, index, bits, method, repeats, guard, ref, goal=2):
    case = corpus["cases"][index]
    name = f"{bits}_{index}_{method}_{repeats}_g{guard}_q{goal}"
    arguments = [str(index), str(bits), str(repeats), str(guard), str(goal)]
    program = args.output / (method + ".elf")
    expected = next(r["elf_sha256"] for r in built["builds"] if r["method"] == method)
    if digest(program) != expected:
        raise ValueError("executable changed after build")
    started = time.monotonic()
    row = dict(
        case=case["id"],
        index=index,
        bits=bits,
        method=method,
        repeats=repeats,
        guard=guard,
        goal=goal,
        arguments=arguments,
        executable_sha256=expected,
        valid=False,
        stdout=name + ".out",
        stderr=name + ".log",
    )
    try:
        command = [str(args.runner), str(program), *arguments]
        if built.get("platform") == "mycpu":
            command.insert(2, "+max_cycles=10000000000000")
        process = subprocess.run(
            command,
            capture_output=True,
            timeout=corpus["timeout_seconds"],
        )
        stdout, stderr = process.stdout, process.stderr
        row["returncode"] = process.returncode
        counter = re.search(rb"XCAL_RV32 exit=(-?\d+) instructions=(\d+)", stderr)
        if counter:
            row.update(target_exit=int(counter[1]), instructions=int(counter[2]))
        else:
            counter = re.search(rb"CORE_RESULT exit=(-?\d+) cycles=(\d+) instret=(\d+)", stderr)
            if counter:
                row.update(target_exit=int(counter[1]), cycles=int(counter[2]),
                           instructions=int(counter[3]))
                counters = re.search(rb"CORE_RESULT [^\r\n]+", stderr)
                row["counters"] = {key.decode(): int(value)
                    for key, value in re.findall(rb"(\w+)=(\d+)", counters[0])}
        if not process.returncode and counter and int(counter[1]) == 0:
            value = json.loads(stdout)
            lo, hi = Fraction(value["lower"]), Fraction(value["upper"])
            rl, rh = map(Fraction, ref)
            row["result"] = value
            row["valid"] = (
                lo <= rl <= rh <= hi
                and (lo == hi == 0 or lo * hi > 0)
                and hi - lo <= min(abs(lo), abs(hi)) / 2**bits
            )
    except subprocess.TimeoutExpired as exc:
        stdout, stderr = exc.stdout or b"", exc.stderr or b""
        row["timeout"] = True
    row["seconds"] = time.monotonic() - started
    (args.output / row["stdout"]).write_bytes(stdout)
    (args.output / row["stderr"]).write_bytes(stderr)
    if "instructions" not in row and not row.get("timeout"):
        raise RuntimeError(
            f"Runner failed before returning target counters: {name}; "
            f"exit={row.get('returncode')}; see {args.output / row['stderr']}"
        )
    return row


def run(args, corpus):
    out = args.output
    built = json.loads((out / "build.json").read_text())
    if built["corpus_sha256"] != digest(MANIFEST):
        raise ValueError("corpus changed after build")
    for name, expected in built["generated_headers"].items():
        if digest(out / name) != expected:
            raise ValueError("generated callback changed after build")
    path = out / "results.json"
    calibration = json.loads(args.tuning.read_text()) if getattr(args, "tuning", None) else None
    if calibration and calibration["corpus_sha256"] != digest(MANIFEST):
        raise ValueError("Calibration corpus differs")
    if path.exists():
        report = json.loads(path.read_text())
        if report["runner_sha256"] != digest(args.runner):
            raise ValueError("emulator changed since the first execution")
        if report["build_sha256"] != digest(out / "build.json"):
            raise ValueError("use a new output directory after rebuilding")
    else:
        references = {}
        if args.references:
            prior = json.loads(args.references.read_text())
            if prior["corpus_sha256"] != digest(MANIFEST):
                raise ValueError("reference corpus differs")
            references = prior["references"]
        report = dict(
            complete=False,
            corpus_sha256=digest(MANIFEST),
            build_sha256=digest(out / "build.json"),
            runner_sha256=digest(args.runner),
            references=references,
            tuning=[],
            records=[],
            comparisons=[],
        )
    chosen = (
        list(range(len(corpus["cases"])))
        if args.cases is None
        else list(map(int, args.cases.split(",")))
    )
    precisions = corpus["bits"] if args.bits is None else list(map(int, args.bits.split(",")))
    for bits in precisions:
        for index in chosen:
            case = corpus["cases"][index]
            key = f"{bits}_{index}"
            if key not in report["references"]:
                report["references"][key] = reference(case, bits)
                save(path, report)
            ref = report["references"][key]
            calibrated = None
            if calibration:
                eligible = [row for row in calibration["tuning"]
                            if row["index"] == index and row["bits"] == bits and row["valid"]]
                if not eligible:
                    raise ValueError("Calibration has no valid choice for this case")
                calibrated = min(eligible, key=lambda row: row["instructions"])
                report["calibration_sha256"] = digest(args.tuning)
            for goal in (calibrated["goal"],) if calibrated else (2, 4, 8):
                for guard in (calibrated["guard"],) if calibrated else corpus["flint_guards"]:
                    if any(
                        r["index"] == index
                        and r["bits"] == bits
                        and r["guard"] == guard
                        and r["goal"] == goal
                        for r in report["tuning"]
                    ):
                        continue
                    row = execute(args, corpus, built, index, bits, "flint", 1, guard, ref, goal)
                    report["tuning"].append(row)
                    save(path, report)
                if any(
                    r["index"] == index and r["bits"] == bits and r["goal"] == goal and r["valid"]
                    for r in report["tuning"]
                ):
                    break
            candidates = [
                r
                for r in report["tuning"]
                if r["index"] == index and r["bits"] == bits and r["valid"]
            ]
            if not candidates:
                # Cancellation can consume hundreds of bits before relative
                # accuracy begins. Give the comparator the same opportunity
                # to increase working precision as Xcal's controller.
                for extra in (128, 256, 512, 1024):
                    guard, goal = extra + 32, extra
                    if not any(
                        r["index"] == index
                        and r["bits"] == bits
                        and r["guard"] == guard
                        and r["goal"] == goal
                        for r in report["tuning"]
                    ):
                        row = execute(
                            args, corpus, built, index, bits, "flint", 1, guard, ref, goal
                        )
                        report["tuning"].append(row)
                        save(path, report)
                candidates = [
                    r
                    for r in report["tuning"]
                    if r["index"] == index and r["bits"] == bits and r["valid"]
                ]
            selected = min(candidates, key=lambda r: r["instructions"]) if candidates else None
            for method in ("flint", "xcal"):
                if method == "flint" and selected is None:
                    continue
                for repeats in corpus["repeats"]:
                    if any(
                        r["index"] == index
                        and r["bits"] == bits
                        and r["method"] == method
                        and r["repeats"] == repeats
                        for r in report["records"]
                    ):
                        continue
                    row = execute(
                        args,
                        corpus,
                        built,
                        index,
                        bits,
                        method,
                        repeats,
                        selected["guard"] if method == "flint" else 16,
                        ref,
                        selected["goal"] if method == "flint" else 2,
                    )
                    report["records"].append(row)
                    save(path, report)
                    print(
                        "PUBLIC_CASE",
                        bits,
                        case["id"],
                        method,
                        repeats,
                        row["valid"],
                        row.get("instructions"),
                        flush=True,
                    )
            if not any(r["index"] == index and r["bits"] == bits for r in report["comparisons"]):
                rows = [r for r in report["records"] if r["index"] == index and r["bits"] == bits]
                comparison = dict(
                    index=index,
                    case=case["id"],
                    bits=bits,
                    common_success=len(rows) == 4 and all(r["valid"] for r in rows),
                )
                if comparison["common_success"]:
                    f1, f3, x1, x3 = [
                        next(
                            r["instructions"]
                            for r in rows
                            if r["method"] == m and r["repeats"] == n
                        )
                        for m, n in [("flint", 1), ("flint", 3), ("xcal", 1), ("xcal", 3)]
                    ]
                    comparison.update(
                        cold_flint_over_xcal=f1 / x1, warm_flint_over_xcal=(f3 - f1) / (x3 - x1)
                    )
                report["comparisons"].append(comparison)
                save(path, report)
    report["complete"] = len(report["comparisons"]) == len(corpus["cases"]) * len(corpus["bits"])
    report["summary"] = {}
    for bits in corpus["bits"]:
        rows = [r for r in report["comparisons"] if r["bits"] == bits and r["common_success"]]
        report["summary"][str(bits)] = dict(common_success=len(rows))
        for label in ("cold", "warm"):
            ratios = [r[label + "_flint_over_xcal"] for r in rows]
            if ratios:
                report["summary"][str(bits)][label] = dict(
                    xcal_wins=sum(r > 1 for r in ratios),
                    geometric_mean=math.exp(sum(map(math.log, ratios)) / len(ratios)),
                    minimum=min(ratios),
                    maximum=max(ratios),
                )
    save(path, report)
    if args.cases is None and args.bits is None and (
        not report["complete"] or not all(r["common_success"] for r in report["comparisons"])
    ):
        raise RuntimeError("The complete public corpus did not pass; see results.json")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "run", "all"))
    parser.add_argument("--cc", default=os.environ.get("RISCV_CC"))
    parser.add_argument("--size")
    parser.add_argument("--lto", action="store_true")
    parser.add_argument("--platform", choices=("rv32emu", "mycpu"), default="rv32emu")
    parser.add_argument(
        "--references", type=Path, help="Reuse independent references for the identical corpus"
    )
    parser.add_argument("--tuning", type=Path,
                        help="Reuse prior guard choices while rerunning every measured executable")
    parser.add_argument(
        "--reuse-flint",
        type=Path,
        help="Reuse prior comparator traces after checking an identical rebuilt load image",
    )
    parser.add_argument("--flint-prefix", type=Path)
    parser.add_argument("--flint-source", type=Path)
    parser.add_argument("--flint-without-lll", action="store_true")
    parser.add_argument(
        "--xcal-library", type=Path, default=ROOT / "build/library-rv32im-software/libxcal.a"
    )
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--output", type=Path, default=ROOT / "build/public-comparison")
    parser.add_argument(
        "--cases", help="Development subset; final completeness still requires the full manifest"
    )
    parser.add_argument(
        "--bits", help="Development subset; final completeness still requires both precisions"
    )
    args = parser.parse_args()
    args.output = args.output.resolve()
    if args.runner:
        args.runner = args.runner.resolve()
    corpus = json.loads(MANIFEST.read_text())
    if args.stage in ("build", "all"):
        build(args, corpus)
    if args.reuse_flint:
        if not args.runner:
            parser.error("--reuse-flint requires --runner")
        reuse_flint(args, corpus)
    if args.stage in ("run", "all"):
        run(args, corpus)


if __name__ == "__main__":
    main()
