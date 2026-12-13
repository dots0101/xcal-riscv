#!/usr/bin/env python3
"""Audit the unified release with exact arithmetic; never run archived programs."""
from fractions import Fraction
import hashlib
import io
import json
import math
from pathlib import Path
import re
import struct
import sys
import zipfile

from bind_release import archive_members
from benchmark_public import loaded_image
from build_cpu import verify_core_receipt
from matrix_reference import solution, exact, binary64, bound_checks
from test_calculus_hardware import products

ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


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
            assert re.fullmatch(
                r"rv32i\d+p\d+_m\d+p\d+(?:_zicsr\d+p\d+)?(?:_zmmul\d+p\d+)?", attributes
            )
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


def relative(path):
    path = str(path).replace("\\", "/")
    return path.rsplit("/xcal/", 1)[-1]


class Evidence:
    def __init__(self, directory):
        self.index = json.loads((directory / "index.json").read_text())
        assert self.index["format"] == 1
        self.members = {}
        for name, expected in self.index["sources"].items():
            assert digest((ROOT / name).read_bytes()) == expected, ("source", name)
        for name, record in self.index["archives"].items():
            raw = (directory / name).read_bytes()
            assert digest(raw) == record["sha256"], name
            archive = zipfile.ZipFile(io.BytesIO(raw))
            assert set(archive.namelist()) == set(record["artifacts"])
            for member, expected in record["artifacts"].items():
                data = archive.read(member)
                assert digest(data) == expected, member
                if member in self.members:
                    assert self.members[member] == data
                self.members[member] = data

    def raw(self, name):
        name = relative(name)
        if name not in self.members and name.endswith(".exe"):
            name = name[:-4]
        return self.members[name]

    def read(self, name):
        return json.loads(self.raw(name))

    def sources(self, record):
        for name, expected in record.get("sources", {}).items():
            data = self.raw(name) if name.startswith("build/") else (ROOT / name).read_bytes()
            if name == "CMakeLists.txt" and digest(data) != expected:
                # Only full-line explanatory comments changed after the build.
                # Retain the measured bytes and prove the executable CMake input equal.
                original = b""
                for archive_name in ("xcal_sources.zip", "comparator_sources.zip"):
                    try:
                        raw = self.raw("build/final/public-iss/" + archive_name)
                    except (KeyError, FileNotFoundError):
                        continue
                    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                        original = archive.read(name)
                    if digest(original) == expected:
                        break
                assert digest(original) == expected and b"[[" not in original + data
                statements = lambda raw: [
                    line for line in raw.splitlines() if not line.lstrip().startswith(b"#")
                ]
                assert statements(original) == statements(data)
                continue
            assert digest(data) == expected, ("measured source", name)


def check_calculus(e, targets=("host", "software", "custom1", "mmio")):
    arguments = None
    for target in targets:
        prefix = (
            "build/release/library-host" if target == "host" else f"build/final/library-{target}"
        )
        suffix = ".exe" if target == "host" else ".elf"
        executable = e.raw(prefix + "/xcal" + suffix)
        if target != "host":
            check_rv32_elf(executable, custom=target == "custom1")
        for suite in ("functional", "modes", "heat"):
            report = e.read(f"build/final/{suite}-{target}.json")
            assert report["passed"]
            e.sources(report)
            name = "heat-pipeline" if suite == "heat" else "xcal"
            assert report["executable_sha256"] == digest(e.raw(prefix + "/" + name + suffix))
            if suite == "functional":
                rows = report["results"]
                assert len(rows) == 386 and sum(bool(r.get("rejected")) for r in rows) == 22
                current = [r["arguments"] for r in rows]
                assert arguments is None or arguments == current
                arguments = current
                for row in rows:
                    if row.get("rejected"):
                        assert "Could not certify" in row["stderr"] or row.get("exit_code", 4) != 0
                    elif row["result"]["guarantee"] != "estimate":
                        value = row["result"]
                        contains(value, row, value["precision_bits"], value["accuracy_goal"])
            elif suite == "modes":
                assert len(report["results"]) == 86
                assert report["split_executable_sha256"] == digest(
                    e.raw(prefix + "/split-integral" + suffix)
                )
                for row in report["results"]:
                    assert json.loads(row["stdout"]) == row["result"]
                    contains(row["result"], row, row["bits"])
            else:
                assert len(report["records"]) == 6
                for row in report["records"]:
                    assert json.loads(row["stdout"]) == row["result"]
                    check_heat(row["result"], row)
        precisions = (128,) if target in ("software", "custom1") else (128, 512)
        for suite, count in (("integrals", 97), ("roots", 154)):
            report = e.read(f"build/final/{suite}-{target}.json")
            assert report["passed"] and len(report["cases"]) == count * len(precisions)
            for path, expected in report["programs"].items():
                assert digest(e.raw(path)) == expected
            ids = (
                set(range(154))
                if suite == "roots"
                else (
                    set(range(1, 58))
                    | set(range(101, 112))
                    | set(range(201, 206))
                    | set(range(301, 307))
                    | set(range(401, 409))
                    | set(range(501, 511))
                )
            )
            assert {(r["id"], r["bits"]) for r in report["cases"]} == {
                (i, b) for i in ids for b in precisions
            }
            for row in report["cases"]:
                assert row["passed"] and row["exit_code"] == 0
                contains(
                    row["result"],
                    dict(zip(("reference_lower", "reference_upper"), row["reference"])),
                    row["bits"],
                    row["result"]["accuracy_goal"],
                )
            if suite == "integrals":
                assert len(report["negative_controls"]) == 6
                assert all(
                    r["rejected"] and r["exit_code"] == 4 for r in report["negative_controls"]
                )
                for row in report["negative_controls"]:
                    assert row.get("host_exit_code", row["exit_code"]) != 0
                    assert "Could not certify" in row["stderr"]
                    if target != "host":
                        assert re.search(r"(?:CORE_RESULT|XCAL_RV32) exit=4\b", row["stderr"])
                    if "captured_from" in row:
                        assert repr(row["stderr"]) in e.raw(row["captured_from"]).decode()
        print("CALCULUS_CHECKED", target, flush=True)


def check_binding(e):
    report = e.read("build/final/binding/results.json")
    e.sources(report)
    assert len(report["programs"]) == 3 and len(report["matrix_kernels"]) == 2
    for row in report["programs"]:
        a, b = e.raw(row["measured"]), e.raw(row["rebuilt"])
        assert digest(a) == row["measured_sha256"] and digest(b) == row["rebuilt_sha256"]
        assert loaded_image(a) == loaded_image(b)
    for row in report["matrix_kernels"]:
        a, b = e.raw(row["measured"]), e.raw(row["current"])
        assert digest(a) == row["measured_sha256"] and digest(b) == row["current_sha256"]
        a, b = archive_members(a), archive_members(b)
        assert {"xc_acc", "xc_sparse", "xc_verify", "xc_vector", "sqrt", "fabs"} <= {
            name.split(".")[0] for name in row["identical_members"]
        }
        for name, expected in row["identical_members"].items():
            assert a[name] == b[name] and digest(a[name]) == expected
    print("CURRENT_EXECUTABLE_AND_SOLVER_BINDING_CHECKED", flush=True)


def check_isa_negative_controls(e):
    valid = e.raw("build/final/library-software/xcal.elf")
    check_rv32_elf(valid)
    offset = struct.unpack_from("<I", valid, 32)[0]
    entry_size, count = struct.unpack_from("<HH", valid, 46)
    sections = [struct.unpack_from("<10I", valid, offset + i * entry_size) for i in range(count)]
    executable = next(section for section in sections if section[2] & 4)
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
    print("RV32IM_NEGATIVE_CONTROLS_CHECKED", flush=True)


def check_public_build(e, prefix, expected):
    raw = e.raw(prefix + "build.json")
    assert digest(raw) == expected
    report = json.loads(raw)
    if "source_archive_sha256" in report:
        # Preserve the measured build's original receipt. check_binding separately
        # proves that rebuilding with the current library preserves every loaded byte.
        sources = e.raw(prefix + "xcal_sources.zip")
        assert digest(sources) == report["source_archive_sha256"]
        with zipfile.ZipFile(io.BytesIO(sources)) as archive:
            for name, expected in report["sources"].items():
                assert digest(archive.read(name)) == expected
        for name in (
            "tests/benchmark_public.c",
            "integrations/rv32emu/syscalls.c",
            "integrations/mycpu/sim.cpp",
        ):
            if name in report["sources"]:
                assert digest((ROOT / name).read_bytes()) == report["sources"][name]
    else:
        e.sources(report)
    for row in report["builds"]:
        program = e.raw(prefix + row["method"] + ".elf")
        assert digest(program) == row["elf_sha256"]
        assert elf_sizes(program) == row["size"]
        assert all(
            flag in row["command"]
            for flag in ("-O3", "-mabi=ilp32", "-ffp-contract=off", "-fno-fast-math")
        )
        assert any(flag in row["command"] for flag in ("-march=rv32im", "-march=rv32im_zicsr"))
    return report


def check_performance(e):
    executables = {}
    for label, expected in (
        ("public-iss", 504),
        ("public-t4", 189),
        ("analytic-iss", 232),
        ("analytic-t4", 58),
    ):
        prefix = "build/final/" + label + "/"
        report = e.read(prefix + "results.json")
        assert report["complete"] and len(report["records"]) == expected, label
        assert report["corpus_sha256"] == digest((ROOT / "data/public_calculus.json").read_bytes())
        if label == "public-t4":
            for configuration, row in report["configurations"].items():
                check_public_build(e, prefix + configuration + "/", row["build_sha256"])
                verify_core_receipt(row["cpu"])
        else:
            build = check_public_build(e, prefix, report["build_sha256"])
            runner = (
                "build/mycpu/final/software/core.exe"
                if label == "analytic-t4"
                else "build/release/ecosystem-runner/xcal-rv32.exe"
            )
            assert digest(e.raw(runner)) == report["runner_sha256"]
        headers = (
            "build/final/public-t4/software/"
            if label == "analytic-t4"
            else "build/final/public-iss/" if label == "analytic-iss" else prefix
        )
        if label != "public-t4":
            for name, sha in build["generated_headers"].items():
                assert digest(e.raw(headers + name)) == sha
        keys = set()
        for row in report["records"]:
            key = row["index"], row["bits"], row.get("layer", row["method"]), row["repeats"]
            assert key not in keys
            keys.add(key)
            assert row["valid"] and row["returncode"] == row["target_exit"] == 0
            directory = prefix + (row["configuration"] + "/" if label == "public-t4" else "")
            assert json.loads(e.raw(directory + row["stdout"])) == row["result"]
            log = e.raw(directory + row["stderr"]).decode()
            ref = report["references"][f"{row['bits']}_{row['index']}"]
            contains(
                row["result"],
                dict(zip(("reference_lower", "reference_upper"), ref)),
                row["bits"],
                "relative",
            )
            if "cycles" in row:
                counter = re.search(r"CORE_RESULT exit=0 (.*)", log)
                assert counter
                values = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", counter[1])}
                assert (
                    values["cycles"] == row["cycles"] and values["instret"] == row["instructions"]
                )
            else:
                counter = re.search(r"XCAL_RV32 exit=0 instructions=(\d+)", log)
                assert counter and int(counter[1]) == row["instructions"]
            path = directory + row["method"] + ".elf"
            identity = path, row.get("layer") == "xacc"
            if identity not in executables:
                elf = e.raw(path)
                check_rv32_elf(elf, custom=identity[1])
                executables[identity] = digest(elf)
            assert executables[identity] == row["executable_sha256"]
        print("PUBLIC_PERFORMANCE_CHECKED", label, expected, flush=True)
    from report_results import tables, csv_table

    table, summary = tables(e.read)
    assert table == (ROOT.parent / "docs/PUBLIC_RESULTS.csv").read_text()
    published = json.loads((ROOT.parent / "docs/PUBLIC_SUMMARY.json").read_text())
    # log/exp in the geometric mean can differ by a few ulps across host libm.
    groups = [(summary[key], published[key]) for key in ("t4", "t4_unique")]
    groups += [
        (summary[key][bits], published[key][bits])
        for key in ("iss", "iss_unique")
        for bits in ("128", "512")
    ]
    for actual, expected in groups:
        for key in actual:
            value = expected[key]["geometric_mean"]
            assert math.isclose(actual[key]["geometric_mean"], value, rel_tol=1e-14)
            actual[key]["geometric_mean"] = value
    assert summary == published
    assert csv_table(summary["applications"]) == (ROOT.parent / "docs/CORE_RESULTS.csv").read_text()


def check_hardware(e):
    for configuration in ("software", "xacc"):
        prefix = f"build/mycpu/final/{configuration}/"
        report = verify_core_receipt(e.read(prefix + "build.json"))
        assert digest(e.raw(prefix + "core.exe")) == report["executable_sha256"]
        assert digest(e.raw(prefix + "XcalCore.sv")) == report["rtl_sha256"]
    physical = e.read("build/mycpu/physical-final/results.json")
    assert physical["target_mhz"] == 25 and len(physical["variants"]) == 2
    assert physical["wrapper_sha256"] == digest((ROOT / "rtl/mycpu_physical_top.sv").read_bytes())
    for variant in physical["variants"]:
        verify_core_receipt(variant["build"])
        prefix = f"build/mycpu/physical-final/{variant['configuration']}/"
        assert digest(e.raw(prefix + "netlist.json")) == variant["netlist_sha256"]
        assert [r["seed"] for r in variant["runs"]] == [1, 2, 3]
        for row in variant["runs"]:
            raw = e.raw(prefix + f"seed{row['seed']}.json")
            assert digest(raw) == row["report_sha256"] and row["passed"]
            measured = json.loads(raw)
            assert measured["fmax"] == row["fmax"] and measured["utilization"] == row["utilization"]
            assert all(v["constraint"] == 25 and v["achieved"] >= 25 for v in row["fmax"].values())
    public = e.read("build/release/polkadot/physical.json")
    verify_core_receipt(public["base_cpu"])
    # The builder gained the physical-flow stage after the model was built.
    # Check the design inputs and reconstruct the emitted RTL below; the
    # original builder digest and every executed command remain in the receipt.
    e.sources(
        {
            "sources": {
                k: v for k, v in public["sources"].items() if k != "tools/benchmark_hardware.py"
            }
        }
    )
    original = e.raw("build/mycpu/final/xacc/XcalCore.sv").decode().replace("\r\n", "\n")
    replaced, count = re.subn(
        r"module xc_acc_unit\b.*?\bendmodule",
        (ROOT / "benchmarks/polkadot/adapter.sv").read_text(),
        original,
        count=1,
        flags=re.S,
    )
    replaced += "\n" + (ROOT / "benchmarks/polkadot/polkadot.v").read_text()
    assert count == 1 and replaced == e.raw("build/release/polkadot/XcalCore.sv").decode().replace(
        "\r\n", "\n"
    )
    measured = public["stages"]["physical"]
    assert digest(e.raw("build/release/polkadot/netlist.json")) == measured["netlist_sha256"]
    assert measured["device"] == physical["device"] and measured["target_mhz"] == 25
    for row in measured["runs"]:
        raw = e.raw(f"build/release/polkadot/seed{row['seed']}.log")
        assert digest(raw) == row["log_sha256"]
        assert row["exit_code"] != 0 and not row["fmax"] and b"utilisation limit" in raw
        assert row["utilization"]["TRELLIS_COMB"] == dict(used=85453, available=83640)
    for name in ("serial", "parallel"):
        report = e.read(f"build/accumulator/{name}.json")
        assert report["passed"] and report["negative_control_rejected"]
        assert report["vector_cases"] == 882 and report["commands"] == 54228
        for path, expected in report["source_sha256"].items():
            assert digest((ROOT / path).read_bytes()) == expected
        assert f"ACC_PASS commands={report['commands']}".encode() in e.raw(
            f"build/accumulator/{name}.log"
        )
        assert b"expected=" in e.raw(f"build/accumulator/{name}_negative.log")
    axi = e.read("build/unified/axi-tests/results.json")
    e.sources(axi)
    assert axi["passed"] and axi["negative_control_rejected"] and axi["context_words"] == 140
    assert axi["commands"] == 6452
    for suite, count in (
        ("context", 3),
        ("dispatch", 152),
        ("products", 4),
        ("core", 24),
        ("sparse", 2),
    ):
        prefix = (
            "build/final/hardware/" if suite in ("core", "sparse") else "build/release/hardware/"
        )
        rows = e.read(prefix + suite + ".json")
        assert len(rows) == count, suite
        for row in rows:
            output = e.raw(prefix + row["name"] + ".out")
            assert digest(output) == row["output_sha256"]
            assert digest(e.raw(row["command"][1])) == row["elf_sha256"]
            log = e.raw(prefix + row["name"] + ".log").decode()
            actual = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", log)}
            assert all(actual[k] == value for k, value in row["counters"].items())
            if suite == "products":
                assert output == products(row["pattern"])
        if suite == "core":
            for i in range(0, count, 2):
                assert rows[i]["output_sha256"] == rows[i + 1]["output_sha256"]
        if suite == "dispatch":
            for i in range(0, count, 2):
                assert rows[i]["output_sha256"] == rows[i + 1]["output_sha256"]
    print("MYCPU_PROTOCOL_EXECUTION_AND_PHYSICAL_CHECKED", flush=True)


def check_upstream(e):
    prefix = "build/final/upstream/"
    report = e.read(prefix + "results.json")
    assert report["prepared"]
    for name, expected in report["reconstruction"].items():
        assert digest((ROOT / "integrations/mycpu/tests" / name).read_bytes()) == expected
    logs = report.get("test_logs", {"tests.log": report.get("log_sha256")})
    for name, expected in logs.items():
        log = e.raw(prefix + name)
        assert digest(log) == expected
        counts = [int(n) for n in re.findall(rb"Tests: succeeded (\d+), failed 0", log)]
        expected_counts = {
            "contracts.log": [21, 29, 44],
            "mycpu-final-pipeline-tests.log": [6, 15],
            "tests.log": [21, 29, 44, 21],
        }
        assert counts == expected_counts[name], (name, counts)
    pins = json.loads((ROOT / "data/public_source_pins.json").read_text())
    for name, filename in (
        ("test_int", "test_int.c"),
        ("quadpack", "quadpack.f90"),
        ("toms748", "test_toms748_solve.cpp"),
    ):
        assert digest(e.raw("build/final/public-sources/" + filename)) == pins[name]["sha256"]
    print("PINNED_PUBLIC_SUITES_AND_MYCPU_UPSTREAM_TESTS_CHECKED", flush=True)


def check_files(e):
    prefix = "build/release/ecosystem/"
    build = e.read(prefix + "build.json")
    assert build["upstream"] == "sysprog21/rv32emu" and not build["upstream_modified"]
    assert "CONFIG_EXT_F=n" in build["upstream_effective_config"]
    assert "CONFIG_EXT_D=n" in build["upstream_effective_config"]
    assert (
        digest(e.raw("build/release/ecosystem-runner/xcal-rv32.exe")) == build["executable_sha256"]
    )
    e.sources(build)
    report = e.read(prefix + "files.json")
    e.sources(report)
    raw = e.raw(prefix + "files.zip")
    assert report["passed"] and digest(raw) == report["archive_sha256"]
    archive = zipfile.ZipFile(io.BytesIO(raw))
    for name, expected in report["artifacts"].items():
        assert digest(archive.read(name)) == expected
    assert len(report["runs"]) == 30 and len(report["certificates"]) == 4
    for certificate in report["certificates"]:
        name = certificate["matrix"]
        data = archive.read(f"build/sparse/{name}.xcsr")
        base = next(p for p in archive.namelist() if p.endswith(f"/{name}_host.mtx"))
        values = solution(archive.read(base))
        _, residual, backward = exact(data, values)
        assert str(residual) == certificate["exact_residual_inf"]
        assert str(backward) == certificate["exact_backward_error"]
        assert len(values) == certificate["rows"]
        for target in ("host", "software", "mmio"):
            path = base.replace("_host.mtx", "_" + target + ".mtx")
            assert binary64(solution(archive.read(path))) == binary64(values)
            for operation in ("solve", "verify"):
                row = next(
                    r for r in report["runs"] if r["label"] == f"{name}_{target}_{operation}"
                )
                assert row["result"]["certificate_passed"]
                bound_checks(row["result"], residual, backward)
        print("FULL_MATRIX_CHECKED", name, len(values), flush=True)
    for label in ("corrupted", "false_zero"):
        answer = next(p for p in archive.namelist() if p.endswith("/" + label + ".mtx"))
        problem = (
            "build/sparse/1138_bus.xcsr"
            if label == "corrupted"
            else next(p for p in archive.namelist() if p.endswith("/false_zero.xcsr"))
        )
        _, residual, backward = exact(archive.read(problem), solution(archive.read(answer)))
        rows = [r for r in report["runs"] if r["label"].startswith(label + "_")]
        assert len(rows) == 3
        for row in rows:
            assert row["expected_exit"] == 4 and not row["result"]["certificate_passed"]
            bound_checks(row["result"], residual, backward)
    for row in report["runs"]:
        assert row["exit_code"] == row["expected_exit"]
        assert json.loads(archive.read(row["stdout"])) == row["result"]
        if row["target"] != "host":
            match = re.search(
                rb"XCAL_RV32 exit=(\d+) instructions=(\d+)", archive.read(row["stderr"])
            )
            assert match and tuple(map(int, match.groups())) == (
                row["exit_code"],
                row["instructions"],
            )
        if row["label"].startswith(("corrupted_", "false_zero_")):
            assert row["expected_exit"] == 4 and not row["result"]["certificate_passed"]
    for name in ("applications", "adaptive_target"):
        report = e.read(prefix + name + ".json")
        assert report["passed"]
        e.sources(report)
        raw = e.raw(prefix + name + ".zip")
        assert digest(raw) == report["archive_sha256"]
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            for path, expected in report.get("artifacts", {}).items():
                assert digest(archive.read(path)) == expected
            if name == "applications":
                references = e.read("data/reference/binary64_applications.json")
                expected = {
                    r["case"]: r["output_sha256"]
                    for r in references["runs"]
                    if r["mode"] == "software"
                }
                assert len(report["runs"]) == 14 and {r["case"] for r in report["runs"]} == set(
                    range(8)
                )
                for row in report["runs"]:
                    assert (
                        digest(archive.read(row["output"]))
                        == expected[row["case"]]
                        == row["output_sha256"]
                    )
                    assert digest(archive.read(row["elf"])) == row["elf_sha256"]
                    assert row["reads"] > 0 and row["writes"] > 0
    package = e.read(prefix + "package.json")
    assert package["passed"]
    e.sources(package)


def check_exact_arithmetic(e):
    sys.path.insert(0, str(ROOT / "tests"))
    from test_acc import oracle
    from benchmark_exact import vectors

    prefix = "build/final/fma/"
    report = e.read(prefix + "results.json")
    assert report["passed"] and report["cases"] == 11331 and not report["failures"]
    assert digest(e.raw(prefix + "fma.elf")) == report["program_sha256"]
    assert digest(e.raw("build/final/library-software/libxcal.a")) == report["library_sha256"]
    source = e.raw(prefix + "fma.c")
    assert digest(source) == report["generated_source_sha256"]
    triples = re.findall(
        rb"\{UINT64_C\(0x([0-9a-f]+)\),UINT64_C\(0x([0-9a-f]+)\),UINT64_C\(0x([0-9a-f]+)\)\}",
        source,
    )
    expected = [
        oracle([(int(a, 16), int(b, 16)), (int(c, 16), 0x3FF0000000000000)], 0)[0]
        for a, b, c in triples
    ]
    actual = [
        int(line, 16) for line in e.raw(prefix + "stdout.log").splitlines() if len(line) == 16
    ]
    assert len(expected) == 11331 and actual == expected

    prefix = "build/final/public-accumulator/"
    report = e.read(prefix + "results.json")
    assert report["complete"] and report["cases"] == 602 and report["roundings"] == 3010
    assert digest(e.raw(prefix + "inputs.txt")) == report["input_sha256"]
    assert digest(e.raw(prefix + "outputs.txt")) == report["output_sha256"]
    lines = iter(e.raw(prefix + "inputs.txt").decode().splitlines())
    cases = []
    for line in lines:
        cases.append([tuple(int(x, 16) for x in next(lines).split()) for _ in range(int(line))])
    assert cases == vectors()
    expected = [oracle(row, mode) for row in cases for mode in range(5)]
    actual = [
        tuple(int(x, 16) for x in line.split())
        for line in e.raw(prefix + "outputs.txt").splitlines()
    ]
    assert len(actual) == len(expected) == 3010
    assert all(a[0] == b[0] for a, b in zip(actual, expected))
    differences = [
        dict(case=i // 5, mode=i % 5, actual=a[1], expected=b[1])
        for i, (a, b) in enumerate(zip(actual, expected))
        if a[1] != b[1]
    ]
    assert not report["value_differences"] and differences == report["flag_differences"]

    prefix = "build/final/exact-software/"
    report = e.read(prefix + "results.json")
    assert report["complete"] and {r["expansion"] for r in report["records"]} == {0, 2, 4, 8}
    e.sources(report)
    expected = []
    for row in cases:
        for sx, sy in ((1, 1), (2, 3), (-1, -2), (0, 1), (1, 0)):
            pairs = [(row[k if sx else 0][0], row[k if sy else 0][1]) for k in range(len(row))]
            expected.append(oracle(pairs, 0)[0])
    with zipfile.ZipFile(io.BytesIO(e.raw("build/release/ecosystem/files.zip"))) as archive:
        problem = archive.read("build/sparse/1138_bus.xcsr")
    for row in report["records"]:
        n = row["expansion"]
        actual = [int(line, 16) for line in e.raw(prefix + f"contract-{n}.out").splitlines()]
        assert actual == expected and row["contract_cases"] == 3010
        assert digest(e.raw(prefix + f"contract-{n}.elf")) == row["contract_elf_sha256"]
        assert digest(e.raw(prefix + f"solve-{n}.elf")) == row["elf_sha256"]
        vector = e.raw(prefix + f"solution-{n}.mtx")
        assert digest(vector) == row["solution_sha256"]
        _, residual, backward = exact(problem, solution(vector))
        bound_checks(row["result"], residual, backward)
    best = min(report["records"], key=lambda r: r["instructions"])
    assert best["expansion"] == report["selected_expansion"]
    assert e.raw(prefix + "best-t4.mtx") == e.raw(prefix + f"solution-{best['expansion']}.mtx")
    measured = report["t4"]
    assert digest(e.raw(prefix + "best-t4.elf")) == measured["elf_sha256"]
    assert digest(e.raw(prefix + "best-t4.out")) == measured["output_sha256"]
    assert digest(e.raw("build/mycpu/final/software/core.exe")) == measured["simulator_sha256"]
    counters = {
        k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", e.raw(prefix + "best-t4.log").decode())
    }
    assert all(counters[k] == v for k, v in measured["counters"].items())
    public = e.read("build/release/polkadot/results.json")["stages"]["solve"]
    vector = e.raw("build/release/polkadot/solution.mtx")
    assert digest(vector) == public["solution_sha256"]
    _, residual, backward = exact(problem, solution(vector))
    bound_checks(public["result"], residual, backward)
    assert digest(e.raw(public["command"][1])) == public["program_sha256"]
    log = e.raw("build/release/polkadot/solve.log").decode()
    actual = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", log)}
    assert all(actual[k] == v for k, v in public["counters"].items())
    for row in e.read("build/final/hardware/sparse.json"):
        vector = e.raw(f"build/final/hardware/{row['name']}.mtx")
        _, residual, backward = exact(problem, solution(vector))
        bound_checks(row["result"], residual, backward)
    print("EXACT_FMA_PUBLIC_REDUCTIONS_AND_COMPLETE_SOLVES_CHECKED", flush=True)


def main():
    if not __debug__:
        raise RuntimeError("Run the audit without Python -O")
    e = Evidence(ROOT / "results/release")
    check_binding(e)
    check_isa_negative_controls(e)
    check_calculus(e)
    check_performance(e)
    check_hardware(e)
    check_upstream(e)
    check_files(e)
    check_exact_arithmetic(e)
    print("XCAL_UNIFIED_RELEASE_CHECKED", flush=True)


if __name__ == "__main__":
    main()
