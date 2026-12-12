#!/usr/bin/env python3
"""Audit the frozen calculus evidence using integers and Fractions only.

No archived executable is run. Numerical references, full outputs, counters,
simulator identity and measured source bytes are checked independently.
"""
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re
import struct
import zipfile

from test_calculus_hardware import products, verify_core_receipt
from matrix_reference import solution, exact, binary64, bound_checks
from test_public_modes import public_cases
from benchmark_calculus import CASES

ROOT = Path(__file__).resolve().parents[1]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_cpu_physical():
    """Bind the selected CPU's routed area/timing to included source pins."""
    reference = ROOT / "data/reference"
    report = json.loads((reference / "cpu_physical.json").read_bytes())
    built = json.loads((reference / "cpu_build.json").read_bytes())
    assert report["completed"] and report["variant"] == built["variant"] == "v13"
    assert report["target_mhz"] == 25
    sources = dict(built["sources"])
    sources["rtl/rv32_physical_top.sv"] = digest((ROOT / "rtl/rv32_physical_top.sv").read_bytes())
    assert report["sources"] == sources
    raw = (reference / "cpu_physical.zip").read_bytes()
    assert digest(raw) == report["archive_sha256"]
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        assert set(archive.namelist()) == set(report["artifacts"])
        for name, expected in report["artifacts"].items():
            assert digest(archive.read(name)) == expected
        assert [r["seed"] for r in report["runs"]] == [1, 2, 3]
        for row in report["runs"]:
            prefix = f"build/v5/v13/seed{row['seed']}"
            measured = json.loads(archive.read(prefix + ".json"))
            assert measured["fmax"] == row["fmax"]
            assert measured["utilization"] == row["utilization"]
            assert row["exit_code"] == 0 and row["passed"]
            assert row["utilization"]["TRELLIS_COMB"]["used"] == 27752
            assert all(
                v["constraint"] == 25 and v["achieved"] >= 25 for v in row["fmax"].values()
            )
            assert b"PASS at 25.00 MHz" in archive.read(prefix + ".log")
    print("CPU_PHYSICAL_CHECKED 27752 LUTs, three routed seeds at 25 MHz", flush=True)


def check_rv32_elf(raw, custom=False):
    """Read actual instruction sections; no disassembler or Git checkout needed."""
    assert raw[:7] == b"\x7fELF\x01\x01\x01"
    assert struct.unpack_from("<H", raw, 18)[0] == 243
    offset = struct.unpack_from("<I", raw, 32)[0]
    entry_size, count, strings = struct.unpack_from("<HHH", raw, 46)
    sections = [struct.unpack_from("<10I", raw, offset + i * entry_size) for i in range(count)]
    names = raw[sections[strings][4] : sections[strings][4] + sections[strings][5]]
    allowed = {0x03, 0x0F, 0x13, 0x17, 0x23, 0x33, 0x37, 0x63, 0x67, 0x6F, 0x73}
    if custom:
        allowed.add(0x2B)
    attributes, instructions = None, 0
    for section in sections:
        name = names[section[0] :].split(b"\0", 1)[0]
        data = raw[section[4] : section[4] + section[5]]
        if name == b".riscv.attributes":
            match = re.search(rb"rv32i[^\0]+", data)
            assert match
            attributes = match[0].decode()
            assert re.fullmatch(r"rv32i\d+p\d+_m\d+p\d+(?:_zmmul\d+p\d+)?", attributes)
        if section[2] & 4:
            assert len(data) % 4 == 0
            for (word,) in struct.iter_unpack("<I", data):
                if word:  # Linker alignment padding is zero.
                    assert word & 0x7F in allowed, (name, hex(word))
                    instructions += 1
    assert attributes and instructions


def elf_sizes(data):
    """Recompute GNU size's text/data/BSS totals from RV32 ELF sections."""
    assert data[:6] == b"\x7fELF\x01\x01"
    header = struct.unpack_from("<16sHHIIIIIHHHHHH", data)
    section_offset, entry_size, count = header[6], header[11], header[12]
    assert entry_size == 40
    sizes = dict(text=0, data=0, bss=0)
    for index in range(count):
        section = struct.unpack_from("<10I", data, section_offset + index * entry_size)
        kind, flags, length = section[1], section[2], section[5]
        if flags & 2:  # SHF_ALLOC
            label = "bss" if kind == 8 else "data" if flags & 1 else "text"
            sizes[label] += length
    return sizes


def accuracy(value, bits, goal="both"):
    lo, hi = Fraction(value["lower"]), Fraction(value["upper"])
    assert lo <= hi
    if goal in ("relative", "both") and lo <= 0 <= hi:
        assert lo == hi == 0, ("unresolved relative accuracy", value)
    if goal == "absolute" or (goal == "mixed" and lo <= 0 <= hi):
        scale = Fraction(1)
    elif goal == "relative":
        scale = min(abs(lo), abs(hi))
    else:
        scale = min(Fraction(1), abs(lo), abs(hi))
    assert hi - lo <= scale / 2**bits, ("accuracy", value, bits, goal)
    return lo, hi


def contains(value, reference, bits, goal="both"):
    lo, hi = accuracy(value, bits, goal)
    rl, rh = Fraction(reference["reference_lower"]), Fraction(reference["reference_upper"])
    assert rl <= rh
    assert lo <= rl <= rh <= hi if lo != hi else rl <= lo <= rh


def check_heat(value, reference):
    center = Fraction(value["center_temperature"])
    error = Fraction(value["discrete_forward_error_upper"])
    rl, rh = Fraction(reference["reference_lower"]), Fraction(reference["reference_upper"])
    n = value["unknowns"]
    assert n >= 7 and not ((n + 1) & n)
    required = Fraction((n + 1) ** 2, 8) * (
        Fraction(value["load_error_upper"]) + Fraction(value["residual_upper"])
    )
    assert 0 <= required <= error < Fraction(1, 10**8)
    assert center - error <= rl <= rh <= center + error


def check_public(archive, runner_sha256, label="public"):
    prefix = label + "/"

    def read(name):
        return json.loads(archive.read(name))

    corpus_bytes = archive.read("sources/data/public_calculus.json")
    corpus = json.loads(corpus_bytes)
    built = read(prefix + "build.json")
    report = read(prefix + "results.json")
    assert report["complete"] and report["runner_sha256"] == runner_sha256
    assert report["corpus_sha256"] == built["corpus_sha256"] == digest(corpus_bytes)
    assert report["build_sha256"] == digest(archive.read(prefix + "build.json"))
    snapshot_bytes = archive.read(prefix + "xcal_sources.zip")
    assert digest(snapshot_bytes) == built["source_archive_sha256"]
    snapshot = zipfile.ZipFile(io.BytesIO(snapshot_bytes))
    assert set(snapshot.namelist()) == set(built["sources"])
    for name, expected in built["sources"].items():
        assert digest(snapshot.read(name)) == expected
        assert digest(archive.read("sources/" + name)) == expected
    if "retained_flint_build_sha256" in built:
        original_bytes = archive.read(prefix + "comparator_build.json")
        assert digest(original_bytes) == built["retained_flint_build_sha256"]
        original = json.loads(original_bytes)
        original_sources = archive.read(prefix + "comparator_sources.zip")
        assert digest(original_sources) == original["source_archive_sha256"]
        old_snapshot = zipfile.ZipFile(io.BytesIO(original_sources))
        for name, expected in original["sources"].items():
            assert digest(old_snapshot.read(name)) == expected
        inputs = {
            "tests/benchmark_public.c",
            "tests/flint_unused_lll.c",
            "integrations/rv32emu/start.S",
            "integrations/rv32emu/syscalls.c",
            "integrations/rv32emu/linker.ld",
        }
        assert set(built["retained_flint_inputs"]) == inputs
        for name in inputs:
            assert original["sources"][name] == built["sources"][name]
        old_corpus = json.loads(old_snapshot.read("data/public_calculus.json"))
        numerical = dict(corpus)
        old_corpus.pop("timeout_seconds")
        numerical.pop("timeout_seconds")
        assert old_corpus == numerical
        assert original["generated_headers"] == built["generated_headers"]
        assert original["compiler"] == built["compiler"]
        assert next(r for r in original["builds"] if r["method"] == "flint") == next(
            r for r in built["builds"] if r["method"] == "flint"
        )
    assert {row["method"] for row in built["builds"]} == {"xcal", "flint"}
    executable_hashes = {}
    for row in built["builds"]:
        executable = archive.read(prefix + row["method"] + ".elf")
        check_rv32_elf(executable)
        executable_hashes[row["method"]] = digest(executable)
        assert executable_hashes[row["method"]] == row["elf_sha256"]
        assert elf_sizes(executable) == row["size"]
        assert ("-flto" in row["command"]) == (label == "public-lto")
        if row["method"] == "xcal":
            library = "software-lto" if label == "public-lto" else "software"
            assert row["libraries"] == {
                "libxcal.a": digest(archive.read("validation/" + library + ".a"))
            }
    for name, expected in built["generated_headers"].items():
        assert digest(archive.read(prefix + name)) == expected
    if "retained_flint_results_sha256" in report:
        raw = archive.read(prefix + "comparator_results.json")
        assert digest(raw) == report["retained_flint_results_sha256"]
        prior = json.loads(raw)
        assert prior["build_sha256"] == built["retained_flint_build_sha256"]
        assert prior["runner_sha256"] == report["runner_sha256"]
        assert prior["corpus_sha256"] == report["corpus_sha256"]
        assert prior["references"] == report["references"]
        assert prior["tuning"] == report["tuning"]
        assert [r for r in prior["records"] if r["method"] == "flint"] == [
            r for r in report["records"] if r["method"] == "flint"
        ]
    expected_pairs = {(i, b) for i in range(len(corpus["cases"])) for b in corpus["bits"]}
    assert len(report["comparisons"]) == len(expected_pairs)
    assert {(r["index"], r["bits"]) for r in report["comparisons"]} == expected_pairs
    assert (
        len(expected_pairs) * len(corpus["flint_guards"])
        <= len(report["tuning"])
        <= len(expected_pairs) * (3 * len(corpus["flint_guards"]) + 4)
    )
    for row in report["tuning"] + report["records"]:
        index, bits = row["index"], row["bits"]
        assert row["case"] == corpus["cases"][index]["id"]
        assert row["arguments"] == list(
            map(str, [index, bits, row["repeats"], row["guard"], row["goal"]])
        )
        assert executable_hashes[row["method"]] == row["executable_sha256"]
        raw = archive.read(prefix + row["stdout"])
        log = archive.read(prefix + row["stderr"])
        valid = False
        if not row.get("timeout"):
            counter = re.search(rb"XCAL_RV32 exit=(-?\d+) instructions=(\d+)", log)
            if counter:
                assert tuple(map(int, counter.groups())) == (
                    row["target_exit"],
                    row["instructions"],
                )
            if row["returncode"] == 0 and counter and int(counter[1]) == 0:
                assert json.loads(raw) == row["result"]
                rl, rh = report["references"][f"{bits}_{index}"]
                try:
                    contains(
                        row["result"],
                        dict(reference_lower=rl, reference_upper=rh),
                        bits,
                        "relative",
                    )
                    valid = True
                except AssertionError:
                    pass
        assert row["valid"] == valid
    for comparison in report["comparisons"]:
        index, bits = comparison["index"], comparison["bits"]
        candidates = [r for r in report["tuning"] if r["index"] == index and r["bits"] == bits]
        initial = [r for r in candidates if r["goal"] <= 8]
        goals = sorted({r["goal"] for r in initial})
        assert goals == [2, 4, 8][: len(goals)]
        for goal in goals:
            group = [r for r in initial if r["goal"] == goal]
            assert sorted(r["guard"] for r in group) == corpus["flint_guards"]
            if goal != goals[-1]:
                assert not any(r["valid"] for r in group)
        recovery = [r for r in candidates if r["goal"] > 8]
        if recovery:
            assert goals == [2, 4, 8] and not any(r["valid"] for r in initial)
            assert sorted((r["guard"], r["goal"]) for r in recovery) == [
                (extra + 32, extra) for extra in (128, 256, 512, 1024)
            ]
        assert all(r["method"] == "flint" and r["repeats"] == 1 for r in candidates)
        valid = [r for r in candidates if r["valid"]]
        rows = [r for r in report["records"] if r["index"] == index and r["bits"] == bits]
        expected = {
            (m, n) for m in (("flint", "xcal") if valid else ("xcal",)) for n in corpus["repeats"]
        }
        assert len(rows) == len(expected)
        assert {(r["method"], r["repeats"]) for r in rows} == expected
        if valid:
            best = min(valid, key=lambda r: r["instructions"])
            for row in rows:
                if row["method"] == "flint":
                    assert row["guard"] == best["guard"]
                    assert row["goal"] == best["goal"]
                    if row["repeats"] == 1:
                        assert row["instructions"] == best["instructions"]
        success = len(rows) == 4 and all(r["valid"] for r in rows)
        assert comparison["common_success"] == success
        if success:
            counts = {(r["method"], r["repeats"]): r["instructions"] for r in rows}
            assert comparison["cold_flint_over_xcal"] == counts["flint", 1] / counts["xcal", 1]
            assert comparison["warm_flint_over_xcal"] == (
                counts["flint", 3] - counts["flint", 1]
            ) / (counts["xcal", 3] - counts["xcal", 1])
    print(
        "PUBLIC_CORPUS_CHECKED",
        len(expected_pairs),
        "case/precision pairs;",
        len(report["tuning"]),
        "precision candidates",
        flush=True,
    )


def main(directory=None):
    directory = directory or ROOT / "results/calculus"
    manifest = json.loads((directory / "manifest.json").read_text())
    raw = (directory / "evidence.zip").read_bytes()
    assert digest(raw) == manifest["archive_sha256"]
    archive = zipfile.ZipFile(io.BytesIO(raw))
    assert set(archive.namelist()) == set(manifest["artifacts"])
    for name, expected in manifest["artifacts"].items():
        assert digest(archive.read(name)) == expected, name
        if name.startswith("sources/"):
            assert digest((ROOT / name[8:]).read_bytes()) == expected, ("source changed", name)
    check_cpu_physical()
    for name in archive.namelist():
        if name.endswith(".elf") and not name.startswith("ablations/"):
            check_rv32_elf(
                archive.read(name), custom="custom1" in name or "hardware/dispatch/" in name
            )
    # Negative controls ensure that an F instruction or an F attribute cannot
    # slip through a file whose remaining bytes come from a valid RV32IM ELF.
    valid = archive.read("validation/rv32.elf")
    offset = struct.unpack_from("<I", valid, 32)[0]
    entry_size, count = struct.unpack_from("<HH", valid, 46)
    executable = next(
        struct.unpack_from("<10I", valid, offset + i * entry_size)
        for i in range(count)
        if struct.unpack_from("<10I", valid, offset + i * entry_size)[2] & 4
    )
    forbidden_opcode = bytearray(valid)
    struct.pack_into("<I", forbidden_opcode, executable[4], 0x00000053)
    forbidden_attribute = valid.replace(b"_m2p0", b"_f2p0", 1)
    assert forbidden_attribute != valid
    for broken in (forbidden_opcode, forbidden_attribute):
        try:
            check_rv32_elf(broken)
        except AssertionError:
            continue
        raise AssertionError("RV32IM audit accepted an F-extension negative control")
    print("RV32IM_ELF_CHECKED instruction sections and two negative controls", flush=True)

    def read(name):
        return json.loads(archive.read(name))

    for platform, executable in [("host", "host.exe"), ("rv32", "rv32.elf"), ("mmio", "mmio.elf")]:
        report = read("validation/" + platform + ".json")
        assert report["passed"]
        assert digest(archive.read("validation/" + executable)) == report["executable_sha256"]
        assert len(report["results"]) == 93 * len(report["requested_bits"]) + 20
        for name, expected in report["sources"].items():
            assert digest(archive.read("sources/" + name)) == expected, (platform, name)
        for row in report["results"]:
            if row.get("rejected"):
                continue
            value = row["result"]
            if value["guarantee"] == "estimate":
                assert row["arguments"] == ["eval", "pi", "0", "128", "--estimate"]
                continue
            contains(value, row, value["precision_bits"], value["accuracy_goal"])
        print("CALCULUS_FUNCTIONAL_CHECKED", platform, len(report["results"]), flush=True)
    host = read("validation/host.json")
    rv32 = read("validation/rv32.json")
    assert read("validation/mmio.json")["runner_sha256"] == rv32["runner_sha256"]
    corpus = read("sources/data/quadpack.json")
    mode_cases = {case["id"] for case in public_cases(corpus)}
    for backend, executable in (
        ("host", "host.exe"),
        ("software", "rv32.elf"),
        ("mmio", "mmio.elf"),
    ):
        modes = read(f"public-modes/{backend}.json")
        assert modes["passed"] and modes["corpus_sha256"] == digest(
            archive.read("sources/data/quadpack.json")
        )
        assert modes["executable_sha256"] == digest(archive.read("validation/" + executable))
        assert modes["split_executable_sha256"] == digest(
            archive.read(f"public-modes/{backend}-split")
        )
        if backend != "host":
            check_rv32_elf(archive.read(f"public-modes/{backend}-split"))
        assert modes["runner_sha256"] == (None if backend == "host" else rv32["runner_sha256"])
        for name, expected in modes["sources"].items():
            assert digest(archive.read("sources/" + name)) == expected
        assert len(modes["results"]) == 2 * len(mode_cases)
        assert {(row["case"], row["bits"]) for row in modes["results"]} == {
            (case, bits) for case in mode_cases for bits in (128, 512)
        }
        device_writes = 0
        for row in modes["results"]:
            assert json.loads(row["stdout"]) == row["result"]
            contains(row["result"], row, row["bits"])
            if backend != "host":
                count = re.search(r"XCAL_RV32 exit=0 instructions=(\d+)", row["stderr"])
                assert count and int(count[1]) == row["instructions"]
                bus = re.search(r"XCAL_AXI clocks=(\d+) reads=(\d+) writes=(\d+)", row["stderr"])
                assert bus
                device_writes += int(bus[3])
        assert (device_writes > 0) == (backend == "mmio")
        print("PUBLIC_MODES_CHECKED", backend, len(modes["results"]), flush=True)
    runner = read("validation/runner_build.json")
    assert (
        runner["executable_sha256"]
        == rv32["runner_sha256"]
        == digest(archive.read("validation/runner.exe"))
    )
    pinned = zipfile.ZipFile(io.BytesIO(archive.read("sources/data/reference/runner_sources.zip")))
    assert set(pinned.namelist()) == set(runner["sources"])
    for name, expected in runner["sources"].items():
        assert digest(pinned.read(name)) == expected
        if name.startswith("build/ecosystem/mycpu/build/generated/"):
            assert digest(archive.read("validation/generated/" + Path(name).name)) == expected
        elif Path(name).suffix in (".c", ".cpp", ".sv"):
            assert digest(archive.read("sources/" + name)) == expected
    print("CURRENT_RUNNER_CHECKED byte-identical runtime and regenerated Chisel HDL", flush=True)
    check_public(archive, rv32["runner_sha256"])
    check_public(archive, rv32["runner_sha256"], "public-lto")
    references = read("public/results.json")["references"]
    variants = [
        variant
        for variant in ("base", "direct")
        if "ablations/" + variant + "/probe.json" in archive.namelist()
    ]
    assert len(variants) in (0, 2)
    for variant in variants:
        prefix = "ablations/" + variant + "/"
        built = read(prefix + "build.json")
        snapshot_bytes = archive.read(prefix + "xcal_sources.zip")
        assert digest(snapshot_bytes) == built["source_archive_sha256"]
        with zipfile.ZipFile(io.BytesIO(snapshot_bytes)) as snapshot:
            for name, expected in built["sources"].items():
                assert digest(snapshot.read(name)) == expected
        rows = read(prefix + "probe.json")
        assert len(rows) == 68
        for row in rows:
            assert row["valid"] and row["target_exit"] == 0
            assert digest(archive.read(prefix + "xcal.elf")) == row["executable_sha256"]
            assert json.loads(archive.read(prefix + row["stdout"])) == row["result"]
            match = re.search(
                rb"XCAL_RV32 exit=0 instructions=(\d+)", archive.read(prefix + row["stderr"])
            )
            assert match and int(match[1]) == row["instructions"]
            lo, hi = references[f"{row['bits']}_{row['index']}"]
            contains(
                row["result"], dict(reference_lower=lo, reference_upper=hi), row["bits"], "relative"
            )
    if variants:
        print("ELEMENTARY_ABLATIONS_CHECKED 136 executions", flush=True)
    build = read("comparison/build.json")
    comparison = read("comparison/results.json")
    assert comparison["passed"] and comparison["case_indices"] == list(range(len(CASES)))
    expected_runs = {
        (expression, a, b, bits, method, repeats)
        for expression, a, b in CASES
        for bits in (128, 512)
        for method in ("flint", "xcal")
        for repeats in (1, 3)
    }
    assert len(comparison["records"]) == len(expected_runs)
    assert {
        tuple(row[key] for key in ("expression", "a", "b", "bits", "method", "repeats"))
        for row in comparison["records"]
    } == expected_runs
    assert len(comparison["comparisons"]) == 2 * len(CASES)
    assert {(row["expression"], row["bits"]) for row in comparison["comparisons"]} == {
        (expression, bits) for expression, _, _ in CASES for bits in (128, 512)
    }
    assert comparison["build_sha256"] == digest(archive.read("comparison/build.json"))
    assert comparison["runner_sha256"] == rv32["runner_sha256"]
    assert build["source_archive_sha256"] == digest(archive.read("comparison/xcal_sources.zip"))
    snapshot = zipfile.ZipFile(io.BytesIO(archive.read("comparison/xcal_sources.zip")))
    for name, expected in build["sources"].items():
        assert digest(snapshot.read(name)) == expected
        assert digest(archive.read("sources/" + name)) == expected, (
            "benchmark source changed",
            name,
        )
    executable_hashes = {
        method: digest(archive.read("comparison/" + method + ".elf"))
        for method in ("xcal", "flint")
    }
    for row in comparison["records"]:
        index, bits, repeats = map(int, row["arguments"][:3])
        assert CASES[index] == (row["expression"], row["a"], row["b"])
        assert (bits, repeats) == (row["bits"], row["repeats"])
        method = row["method"]
        assert executable_hashes[method] == row["executable_sha256"]
        assert json.loads(archive.read("comparison/" + row["stdout"])) == row["result"]
        counter = re.search(
            rb"XCAL_RV32 exit=0 instructions=(\d+)", archive.read("comparison/" + row["stderr"])
        )
        assert counter and int(counter[1]) == row["instructions"] > 0
        contains(row["result"], row, row["bits"])
        assert row["result"]["heap_high_water_bytes"] > 0
    guards = list(range(4, 17)) + [32, 64]
    assert comparison["flint_guards"] == guards
    tuning = comparison["flint_tuning"]
    assert len(tuning) == 2 * len(CASES) * len(guards)
    for row in tuning:
        assert row["method"] == "flint" and row["repeats"] == 1
        assert executable_hashes["flint"] == row["executable_sha256"]
        counter = re.search(
            rb"XCAL_RV32 exit=(-?\d+) instructions=(\d+)",
            archive.read("comparison/" + row["stderr"]),
        )
        assert counter and tuple(map(int, counter.groups())) == (
            row["target_exit"],
            row["instructions"],
        )
        valid = False
        if row["returncode"] == 0:
            assert json.loads(archive.read("comparison/" + row["stdout"])) == row["result"]
            try:
                contains(row["result"], row, row["bits"])
                valid = row["target_exit"] == 0
            except AssertionError:
                pass  # Retain candidates that fail the identical numerical contract.
        assert valid == row["valid"]
    for comparison_row in comparison["comparisons"]:
        rows = [
            r
            for r in comparison["records"]
            if r["bits"] == comparison_row["bits"]
            and r["expression"] == comparison_row["expression"]
        ]
        counts = {(r["method"], r["repeats"]): r["instructions"] for r in rows}
        cold = counts["flint", 1] / counts["xcal", 1]
        warm = (counts["flint", 3] - counts["flint", 1]) / (counts["xcal", 3] - counts["xcal", 1])
        assert cold == comparison_row["cold_flint_over_xcal"]
        assert warm == comparison_row["warm_flint_over_xcal"]
        candidates = [
            r
            for r in tuning
            if r["bits"] == comparison_row["bits"]
            and r["expression"] == comparison_row["expression"]
        ]
        assert sorted(r["flint_work_guard"] for r in candidates) == guards
        best = min((r for r in candidates if r["valid"]), key=lambda r: r["instructions"])
        assert best["flint_work_guard"] == comparison_row["flint_work_guard"]
        assert counts["flint", 1] == best["instructions"]
        for row in rows:
            if row["method"] == "flint":
                assert row["flint_work_guard"] == best["flint_work_guard"]
                assert row["arguments"][-1] == str(best["flint_work_guard"])
    print(
        f"CALCULUS_COMPETITORS_CHECKED {len(expected_runs)} runs and {len(tuning)} "
        "precision candidates, cold and warm retained",
        flush=True,
    )

    hardware_build = read("hardware/build.json")
    for name, expected in hardware_build["sources"].items():
        assert digest(archive.read("sources/" + name)) == expected
    multipliers = read("hardware/multipliers/results.json")
    assert {r["pattern"] for r in multipliers} == set(range(4))
    for row in multipliers:
        prefix = "hardware/multipliers/pattern" + str(row["pattern"])
        assert row["passed"] and row["shapes"] == 4290
        assert digest(archive.read(prefix + ".elf")) == row["elf_sha256"]
        raw = archive.read(prefix + ".out")
        assert digest(raw) == row["output_sha256"]
        assert raw == products(row["pattern"])
        assert row["runner_sha256"] == rv32["runner_sha256"]
        assert re.search(rb"XCAL_RV32 exit=0 instructions=\d+", archive.read(prefix + ".log"))
    print("CALCULUS_INTEGER_PRODUCTS_CHECKED 17160", flush=True)

    pipeline = {}
    for backend in ("host", "software", "mmio"):
        report = read(f"pipeline/{backend}.json")
        assert report["passed"] and len(report["records"]) == 6
        extension = "exe" if backend == "host" else "elf"
        assert (
            digest(archive.read(f"pipeline/{backend}.{extension}")) == report["executable_sha256"]
        )
        for name, expected in report["sources"].items():
            assert digest(archive.read("sources/" + name)) == expected
        for row in report["records"]:
            assert json.loads(row["stdout"]) == row["result"]
            check_heat(row["result"], row)
            if backend != "host":
                assert report["runner_sha256"] == rv32["runner_sha256"]
                assert re.search(r"XCAL_RV32 exit=0 instructions=\d+", row["stderr"])
        pipeline[backend] = report
    for i in range(6):
        assert len({pipeline[b]["records"][i]["stdout"] for b in pipeline}) == 1
    print("COUPLED_HEAT_PIPELINE_CHECKED 18 runs, identical outputs", flush=True)
    cpu = read("hardware/core/results.json")
    assert {(r["case"], r["backend"]) for r in cpu} == {
        (i, b) for i in range(5) for b in ("software", "custom1")
    }
    receipt = verify_core_receipt(read("hardware/core/simulator_build.json"))
    assert digest(archive.read("sources/tools/build_cpu.py")) == receipt["builder_sha256"]
    assert digest(archive.read("hardware/core/simulator.exe")) == receipt["executable_sha256"]
    for row in cpu:
        prefix = f"hardware/core/case{row['case']}_{row['backend']}"
        assert row["simulator_sha256"] == receipt["executable_sha256"]
        assert digest(archive.read("validation/" + row["backend"] + ".a")) == row["library_sha256"]
        assert digest(archive.read(prefix + ".elf")) == row["metadata"]["elf_sha256"]
        value = json.loads(archive.read(prefix + ".out"))
        assert value == row["result"]
        counter = re.search(
            rb"CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)", archive.read(prefix + ".log")
        )
        assert counter and tuple(map(int, counter.groups())) == (row["cycles"], row["instructions"])
        if row["case"] == 4:
            reference = next(
                r for r in pipeline["host"]["records"] if r["arguments"] == ["3", "exp(-x*x)"]
            )
            check_heat(value, reference)
            continue
        lo, hi = accuracy(value, value["precision_bits"])
        if row["case"] == 0:
            assert 0 < lo < hi and lo**3 < 2 < hi**3 and value["unique_root"]
        else:
            parameters = {
                1: ["integrate", "exp(-x*x)", "0", "1", "512"],
                2: ["pv", "exp(x)", "-1", "1", "0", "256"],
                3: ["integrate", "1/(1+x*x)", "0", "inf", "256"],
            }[row["case"]]
            reference = next(r for r in host["results"] if r["arguments"] == parameters)
            contains(value, reference, value["precision_bits"])
    for case in range(5):
        assert archive.read(f"hardware/core/case{case}_software.out") == archive.read(
            f"hardware/core/case{case}_custom1.out"
        )
    dispatch = read("hardware/dispatch/results.json")
    shapes = {
        (pattern, words, square, hardware)
        for pattern in (0, 1)
        for words in (8, 12, 13, 14, 15, 16, 24, 32, 65)
        for square in (0, 1)
        for hardware in (0, 1)
    }
    assert len(dispatch) == len(shapes)
    assert {(r["pattern"], r["words"], r["square"], r["hardware"]) for r in dispatch} == shapes
    outputs = {}
    for row in dispatch:
        prefix = "hardware/dispatch/" + row["program"][:-4]
        assert digest(archive.read(prefix + ".elf")) == row["metadata"]["elf_sha256"]
        output = archive.read(prefix + ".out")
        assert digest(output) == row["output_sha256"]
        assert row["simulator_sha256"] == receipt["executable_sha256"]
        match = re.search(
            rb"CORE_RESULT exit=0 cycles=(\d+) instret=(\d+)", archive.read(prefix + ".log")
        )
        assert match and tuple(map(int, match.groups())) == (row["cycles"], row["instructions"])
        key = row["pattern"], row["words"], row["square"]
        if key in outputs:
            assert output == outputs[key]
        outputs[key] = output
    print("PRODUCT_DISPATCH_CHECKED", len(dispatch), "clocked CPU executions", flush=True)
    for name in ("serial", "parallel"):
        protocol = read("validation/accumulator/" + name + ".json")
        assert protocol["passed"] and protocol["negative_control_rejected"]
        assert protocol["serial_multiplier"] == (name == "serial")
        for path, expected in protocol["source_sha256"].items():
            assert digest(archive.read("sources/" + path)) == expected
        log = archive.read("validation/accumulator/" + name + ".log")
        assert b"ACC_PASS commands=" + str(protocol["commands"]).encode() in log
        negative = archive.read("validation/accumulator/" + name + "_negative.log")
        assert b"actual=" in negative and b"expected=" in negative
    print("CURRENT_CPU_REBUILD_AND_PROTOCOL_CHECKED", flush=True)

    package = read("validation/package.json")
    assert package["passed"]
    for name, expected in package["sources"].items():
        assert digest(archive.read("sources/" + name)) == expected
    applications = read("validation/applications.json")
    raw = archive.read("validation/applications.zip")
    assert applications["passed"] and digest(raw) == applications["archive_sha256"]
    assert applications["runner_sha256"] == rv32["runner_sha256"]
    for name, expected in applications["sources"].items():
        assert digest(archive.read("sources/" + name)) == expected
    reference = json.loads((ROOT / "data/reference/binary64_applications.json").read_text())
    expected = {r["case"]: r["output_sha256"] for r in reference["runs"] if r["mode"] == "software"}
    assert len(applications["runs"]) == 14
    assert {r["case"] for r in applications["runs"]} == set(range(8))
    with zipfile.ZipFile(io.BytesIO(raw)) as records:
        assert digest(records.read("inputs/libxcal.a")) == applications["library_sha256"]
        for row in applications["runs"]:
            assert digest(records.read(row["elf"])) == row["elf_sha256"]
            check_rv32_elf(records.read(row["elf"]))
            assert (
                digest(records.read(row["output"])) == row["output_sha256"] == expected[row["case"]]
            )
            assert row["reads"] > 0 and row["writes"] > 0
    print("CURRENT_APPLICATIONS_CHECKED 8 workloads, 14 AXI runs", flush=True)
    files = read("validation/files.json")
    raw = archive.read("validation/files.zip")
    assert files["passed"] and digest(raw) == files["archive_sha256"]
    assert files["runner_sha256"] == rv32["runner_sha256"]
    for name, expected in files["sources"].items():
        assert digest(archive.read("sources/" + name)) == expected
    with zipfile.ZipFile(io.BytesIO(raw)) as records:
        for name, expected in files["artifacts"].items():
            assert digest(records.read(name)) == expected
            if name.endswith(".elf"):
                check_rv32_elf(records.read(name))
        assert len(files["runs"]) == 30
        assert {r["matrix"] for r in files["certificates"]} == {
            "1138_bus",
            "thermal1",
            "bcsstk18",
            "G2_circuit",
        }
        for certificate in files["certificates"]:
            name = certificate["matrix"]
            problem = records.read(f"build/sparse/{name}.xcsr")
            x = solution(records.read(f"build/ecosystem/files/{name}_host.mtx"))
            _, residual, backward = exact(problem, x)
            assert str(backward) == certificate["exact_backward_error"]
            expected_labels = {
                f"{name}_{backend}_{operation}"
                for backend in ("host", "software", "mmio")
                for operation in ("solve", "verify")
            }
            actual_labels = {r["label"] for r in files["runs"] if r["label"].startswith(name + "_")}
            assert actual_labels == expected_labels
            for backend in ("software", "mmio"):
                assert binary64(
                    solution(records.read(f"build/ecosystem/files/{name}_{backend}.mtx"))
                ) == binary64(x)
            for row in files["runs"]:
                if row["label"].startswith(name + "_"):
                    bound_checks(row["result"], residual, backward)
        for label, problem, answer in [
            ("corrupted", "build/sparse/1138_bus.xcsr", "corrupted.mtx"),
            ("false_zero", "build/ecosystem/files/false_zero.xcsr", "false_zero.mtx"),
        ]:
            _, residual, backward = exact(
                records.read(problem), solution(records.read("build/ecosystem/files/" + answer))
            )
            for row in files["runs"]:
                if row["label"].startswith(label + "_"):
                    assert row["expected_exit"] == 4 and not row["result"]["certificate_passed"]
                    bound_checks(row["result"], residual, backward)
        for row in files["runs"]:
            assert row["exit_code"] == row["expected_exit"]
            assert json.loads(records.read(row["stdout"])) == row["result"]
            if row["target"] != "host":
                counter = re.search(
                    rb"XCAL_RV32 exit=(\d+) instructions=(\d+)", records.read(row["stderr"])
                )
                assert counter and tuple(map(int, counter.groups())) == (
                    row["exit_code"],
                    row["instructions"],
                )
    print(
        "CURRENT_MATRIX_WORKFLOW_CHECKED 30 runs, 12 full solves, all CSR rows checked exactly",
        flush=True,
    )
    print("CALCULUS_FULL_CPU_CHECKED 5 complete workloads, identical outputs", flush=True)
    print("CURRENT_CALCULUS_EVIDENCE_CHECKED", flush=True)


if __name__ == "__main__":
    main()
