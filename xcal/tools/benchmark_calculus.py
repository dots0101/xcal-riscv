#!/usr/bin/env python3
"""Build and compare native RV32IM certified integration with FLINT.

Both methods run through the same supplied rv32emu executable. Python/FLINT
on the host only constructs independent, tighter reference enclosures. The
reported counter is retired instructions, never full CPU cycles. Warm cost
is the difference between three calls and one call, divided by two.
"""
import argparse
from fractions import Fraction
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
CASES = [
    ("exp(-x*x)", "0", "1"),
    ("log(x)", "0.5", "2"),
    ("1/(1+x*x)", "0", "1"),
    ("sin(x*x)", "0", "3"),
    ("1/(1+25*x*x)", "-1", "1"),
    ("exp(sin(x))*log(1+x*x)", "0", "1"),
    ("sin(10*x)/sqrt(x*(1-x))", "0", "1"),
    ("pi*sin(5*(1-cos(pi*x)))", "0", "1"),
]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_files():
    paths = [ROOT / "CMakeLists.txt"]
    for directory in (
        "src",
        "include",
        "cmake",
        "data",
        "vendor/libbf-2025-06-03",
        "vendor/musl-1.2.5",
        "integrations/rv32emu",
    ):
        paths.extend(p for p in (ROOT / directory).rglob("*")
                     if p.is_file() and "reference" not in p.relative_to(ROOT).parts)
    paths.extend(
        ROOT / p
        for p in (
            "tests/benchmark_calculus.c",
            "tests/flint_unused_lll.c",
            "tests/benchmark_public.c",
            "tools/benchmark_public.py",
            "tools/benchmark_calculus.py",
            "tools/build_calculus_competitor.sh",
        )
    )
    return sorted(paths)


def build(args):
    out = args.output
    out.mkdir(parents=True, exist_ok=True)
    cc = args.cc
    if not cc or not args.flint_prefix:
        raise ValueError("build requires --cc (or RISCV_CC) and --flint-prefix")
    source = getattr(args, "source", ROOT / "tests/benchmark_calculus.c")
    platform = getattr(args, "platform", "rv32emu")
    runtime = ROOT / "integrations" / platform
    records = []
    common = [
        "-O3",
        "-std=c11",
        "-march=rv32im_zicsr" if platform == "mycpu" else "-march=rv32im",
        "-mabi=ilp32",
        "-ffunction-sections",
        "-fdata-sections",
        "-ffp-contract=off",
        "-fno-fast-math",
        "-DXCAL_TRACK_HEAP",
        "-nostartfiles",
        "-Wl,--gc-sections",
        "-T" + str(runtime / "linker.ld"),
    ]
    if getattr(args, "lto", False):
        common.append("-flto")
    for method in ("flint", "xcal"):
        program = out / (method + ".elf")
        command = [
            cc,
            *common,
            "-I" + str(out),
            str(source),
            str(runtime / "start.S"),
            str(ROOT / "integrations/rv32emu/syscalls.c"),
        ]
        if method == "flint":
            prefix = args.flint_prefix.resolve()
            libraries = [prefix / "lib" / name for name in ("libflint.a", "libmpfr.a", "libgmp.a")]
            command += [
                "-DUSE_FLINT",
                "-I" + str(prefix / "include/flint"),
                "-I" + str(prefix / "include"),
            ]
            if args.flint_without_lll:
                command += [str(ROOT / "tests/flint_unused_lll.c")]
        else:
            libraries = [args.xcal_library.resolve()]
            command += ["-I" + str(ROOT / "include"), "-I" + str(ROOT / "vendor/libbf-2025-06-03")]
        command += [
            *map(str, libraries),
            "-lm",
            "-Wl,-Map," + str(out / (method + ".map")),
            "-o",
            str(program),
        ]
        process = subprocess.run(command, capture_output=True, text=True)
        (out / (method + "_build.log")).write_text(process.stdout + process.stderr)
        if process.returncode:
            raise RuntimeError(process.stdout + process.stderr)
        size_tool = args.size or str(Path(cc).with_name(Path(cc).name.replace("gcc", "size")))
        size_text = subprocess.check_output([size_tool, str(program)], text=True)
        sizes = list(map(int, size_text.splitlines()[-1].split()[:3]))
        records.append(
            dict(
                method=method,
                command=command,
                elf_sha256=digest(program),
                libraries={p.name: digest(p) for p in libraries},
                size=dict(zip(("text", "data", "bss"), sizes)),
            )
        )
    sources = {p.relative_to(ROOT).as_posix(): digest(p) for p in source_files()}
    if platform == "mycpu":
        for name in ("start.S", "linker.ld"):
            path = runtime / name
            sources[path.relative_to(ROOT).as_posix()] = digest(path)
    with zipfile.ZipFile(out / "xcal_sources.zip", "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sources:
            archive.write(ROOT / name, name)
    report = dict(
        platform=platform,
        builds=records,
        sources=sources,
        source_archive_sha256=digest(out / "xcal_sources.zip"),
        compiler=subprocess.check_output([cc, "--version"], text=True).splitlines()[0],
        flint_excluded_modules=["fmpz_lll"] if args.flint_without_lll else [],
        flint_integration_algorithms_modified=False,
        unused_dispatch_guards="Any excluded LLL call exits 77; no substituted numerical result.",
        heap_metric="Peak newlib program-break growth, including allocator overhead and retained free memory; excludes stack.",
        methods_have_identical_heap_instrumentation=True,
    )
    report["dependency_sources"] = [
        json.loads(p.read_text())
        for p in sorted(args.flint_prefix.resolve().parent.glob("*-source.json"))
    ]
    (out / "build.json").write_text(json.dumps(report, indent=2) + "\n")


def run(args):
    if not args.runner:
        raise ValueError("run requires --runner")
    sys.path.insert(0, str(ROOT))
    from tools.oracles.highprec import integrate

    out = args.output
    built = json.loads((out / "build.json").read_text())
    runner = args.runner.resolve()
    report = dict(
        passed=False,
        case_indices=args.cases,
        runner_sha256=digest(runner),
        build_sha256=digest(out / "build.json"),
        metric="rv32emu retired instructions",
        cold_definition="one call including process/context setup and teardown",
        warm_definition="(three-call process instructions - one-call process instructions) / 2",
        flint_guards=list(range(4, 17)) + [32, 64],
        flint_selection="Fastest valid cold execution per integral/precision; tuning cost excluded in FLINT favor.",
        flint_tuning=[],
        records=[],
        comparisons=[],
    )

    def save():
        (out / "results.json").write_text(json.dumps(report, indent=2) + "\n")

    for bits in map(int, args.bits.split(",")):
        for index, (expression, a, b) in enumerate(CASES):
            if index not in args.cases:
                continue
            if index >= 6:
                from flint import ctx
                from test_public_modes import rational, reference as public_reference

                with ctx.workprec(bits + 512):
                    value = public_reference("qaws")
                    rl, rh = rational(value.lower()), rational(value.upper())
            else:
                reference = integrate(expression, a, b, digits=bits // 3 + 80).report
                rl, rh = Fraction(reference["exact_lower_bound"]), Fraction(
                    reference["exact_upper_bound"]
                )

            def execute(method, repeats, guard=None):
                program = out / (method + ".elf")
                expected = next(r for r in built["builds"] if r["method"] == method)["elf_sha256"]
                if digest(program) != expected:
                    raise ValueError("executable changed after build: " + method)
                arguments = [str(index), str(bits), str(repeats)]
                if guard is not None:
                    arguments.append(str(guard))
                name = f"{bits}_{index}_{method}_{repeats}" + (
                    f"_g{guard}" if guard is not None else ""
                )
                started = time.monotonic()
                process = subprocess.run(
                    [str(runner), str(program), *arguments],
                    capture_output=True,
                    timeout=args.timeout,
                )
                (out / (name + ".out")).write_bytes(process.stdout)
                (out / (name + ".log")).write_bytes(process.stderr)
                value = json.loads(process.stdout) if process.returncode == 0 else None
                valid = False
                if value:
                    lo, hi = Fraction(value["lower"]), Fraction(value["upper"])
                    valid = (
                        lo <= rl <= rh <= hi
                        and hi - lo <= min(Fraction(1), abs(lo), abs(hi)) / 2**bits
                    )
                counter = re.search(rb"XCAL_RV32 exit=(-?\d+) instructions=(\d+)", process.stderr)
                if counter is None:
                    raise ValueError((name, "missing official runner counter"))
                valid = valid and int(counter[1]) == 0
                return dict(
                    method=method,
                    expression=expression,
                    a=a,
                    b=b,
                    bits=bits,
                    repeats=repeats,
                    instructions=int(counter[2]),
                    seconds=time.monotonic() - started,
                    result=value,
                    returncode=process.returncode,
                    target_exit=int(counter[1]),
                    valid=valid,
                    arguments=arguments,
                    flint_work_guard=guard,
                    executable_sha256=expected,
                    reference_lower=str(rl),
                    reference_upper=str(rh),
                    stdout=name + ".out",
                    stderr=name + ".log",
                )

            candidates = []
            for guard in report["flint_guards"]:
                row = execute("flint", 1, guard)
                candidates.append(row)
                report["flint_tuning"].append(row)
                save()
            valid_candidates = [r for r in candidates if r["valid"]]
            if not valid_candidates:
                raise ValueError(
                    (bits, expression, "no FLINT precision candidate meets the contract")
                )
            selected = min(valid_candidates, key=lambda r: r["instructions"])
            guard = selected["flint_work_guard"]
            print("CALCULUS_FLINT_TUNED", bits, index, guard, selected["instructions"], flush=True)
            rows = []
            for method in ("flint", "xcal"):
                for repeats in (1, 3):
                    row = execute(method, repeats, guard if method == "flint" else None)
                    if not row["valid"] or row["returncode"] or row["target_exit"]:
                        raise ValueError(
                            (bits, expression, method, "failed matched execution", row)
                        )
                    if (
                        method == "flint"
                        and repeats == 1
                        and row["instructions"] != selected["instructions"]
                    ):
                        raise ValueError("FLINT selected cold count changed on replay")
                    rows.append(row)
                    report["records"].append(row)
                    save()
                    print(
                        "CALCULUS_BENCH",
                        bits,
                        index,
                        method,
                        repeats,
                        row["instructions"],
                        flush=True,
                    )
            flint_cold, flint_three, xcal_cold, xcal_three = [r["instructions"] for r in rows]
            comparison = dict(
                expression=expression,
                bits=bits,
                flint_work_guard=guard,
                cold_flint_over_xcal=flint_cold / xcal_cold,
                warm_flint_over_xcal=(flint_three - flint_cold) / (xcal_three - xcal_cold),
            )
            report["comparisons"].append(comparison)
            print("CALCULUS_RATIO", json.dumps(comparison), flush=True)
    report["passed"] = True
    save()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("build", "run", "all"))
    parser.add_argument("--cc", default=os.environ.get("RISCV_CC"))
    parser.add_argument("--size", help="RISC-V size utility (default: compiler prefix + size)")
    parser.add_argument("--lto", action="store_true", help="Link libraries built with -flto")
    parser.add_argument("--platform", choices=("rv32emu", "mycpu"), default="rv32emu")
    parser.add_argument("--flint-prefix", type=Path)
    parser.add_argument(
        "--flint-without-lll",
        action="store_true",
        help="Port with unused LLL omitted; any accidental call fails",
    )
    parser.add_argument(
        "--xcal-library", type=Path, default=ROOT / "build/library-rv32im-software/libxcal.a"
    )
    parser.add_argument("--runner", type=Path)
    parser.add_argument("--bits", default="128,512")
    parser.add_argument("--cases", default=",".join(map(str, range(len(CASES)))))
    parser.add_argument("--timeout", type=float, default=1800)
    parser.add_argument("--output", type=Path, default=ROOT / "build/calculus-comparison")
    args = parser.parse_args()
    args.cases = list(map(int, args.cases.split(",")))
    if not args.cases or any(i < 0 or i >= len(CASES) for i in args.cases):
        parser.error("invalid case index")
    args.output = args.output.resolve()
    if args.stage in ("build", "all"):
        build(args)
    if args.stage in ("run", "all"):
        run(args)


if __name__ == "__main__":
    main()
