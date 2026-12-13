#!/usr/bin/env python3
"""Validate the actual RTL through its external handshake interface."""
import argparse, ctypes as C, hashlib, json, math, os, random, re, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_acc import Acc, bits, oracle


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--library", type=Path, required=True)
    p.add_argument("--cases", type=int, default=700)
    p.add_argument("--parallel-multiplier", action="store_true")
    p.add_argument(
        "--simulator",
        choices=("iverilog", "verilator"),
        default="verilator" if os.name == "nt" else "iverilog",
    )
    a = p.parse_args()
    lib = C.CDLL(str(a.library.resolve()))
    lib.xc_acc_clear.argtypes = [C.POINTER(Acc)]
    lib.xc_acc_execute_r4.argtypes = [
        C.POINTER(Acc),
        C.c_uint32,
        C.c_uint32,
        C.c_uint32,
        C.c_uint32,
        C.POINTER(C.c_uint32),
    ]
    s = Acc()
    lib.xc_acc_clear(C.byref(s))
    rng = random.Random(0xACC64)
    lines = []

    def command(op, aa=0, bb=0, rm=0, rs1=None, rs2=None, kind=0, stall=None, cc=0):
        if rs1 is None:
            rs1 = 5 if op in (1, 2, 5, 6, 7) else 0
        if rs2 is None:
            rs2 = 6 if op in (1, 2, 6, 7) else 0
        insn = 0x2B | 7 << 7 | op << 12 | rs1 << 15 | rs2 << 20 | rm << 25
        out = C.c_uint32()
        illegal = lib.xc_acc_execute_r4(C.byref(s), insn, aa, bb, cc, C.byref(out)) != 0
        if kind:
            lib.xc_acc_clear(C.byref(s))
        lines.append(
            f"{kind} {insn:08x} {aa:08x} {bb:08x} {cc:08x} {out.value:08x} {int(illegal)} {rng.randrange(3)} {rng.randrange(4) if stall is None else stall}"
        )
        return out.value

    pairs_seen = 0
    edge = [
        0,
        1,
        0x8000000000000000,
        0x10000000000000,
        bits(1),
        bits(-1),
        bits(1e300),
        bits(-1e300),
        0x7FEFFFFFFFFFFFFF,
        0x7FF0000000000000,
        0xFFF0000000000000,
        0x7FF0000000000001,
        0x7FF8000000000000,
    ]
    cases = [[(x, y)] for x in edge for y in edge]
    cases += [
        [(bits(1), bits(1)), (bits(2**-53), bits(1))],
        [(bits(1e300), bits(1e300)), (bits(1), bits(1)), (bits(-1e300), bits(1e300))],
        [(0x10000000000000, bits(1 - 2**-53))],
        [(1, bits(0.5))],
        [],
    ]
    for sign in (1, -1):
        for delta in (0.25, 0.5, 0.75, 1):
            cases.append(
                [
                    (bits(sign * sys.float_info.max), bits(1)),
                    (bits(sign * math.ldexp(delta, 971)), bits(1)),
                ]
            )
    for i in range(a.cases):
        pairs = [(rng.getrandbits(64), rng.getrandbits(64)) for _ in range(rng.randrange(1, 18))]
        if i % 3 == 0:
            pairs += [(x ^ (1 << 63), y) for x, y in pairs]
            rng.shuffle(pairs)
        cases.append(pairs)
    for n, pairs in enumerate(cases):
        command(0)
        for x, y in pairs:
            command(1, x & 0xFFFFFFFF, x >> 32)
            command(2, y & 0xFFFFFFFF, y >> 32)
            pairs_seen += 1
        for rm in range(5):
            lo = command(3, rm=rm)
            hi = command(4, rm=rm)
            flag = command(5, 136)
            assert (hi << 32 | lo, flag) == oracle(pairs, rm)
        if n % 29 == 0:
            snapshot = [command(5, i) for i in range(140)]
            command(0)
            for i, w in enumerate(snapshot):
                command(6, i, w)
            command(3)
            command(4)
        # Malformed encodings must not modify the accumulated value.
        if n % 47 == 0:
            command(0, rm=1)
            command(7, rm=1)
            command(3, rm=7)
            command(5, 140)
            command(6, 140, 0)
            command(3)
            command(4)
    # Interrupt both multiplication/accumulation and rounding; the specified
    # flush/reset contract clears the context, so the next result is +0.
    for kind in (1, 2):
        for delay in (0, 1, 3):
            command(0)
            command(1, bits(-1) & 0xFFFFFFFF, bits(-1) >> 32)
            command(2, bits(1) & 0xFFFFFFFF, bits(1) >> 32, kind=kind, stall=delay)
            command(3)
            command(4)
        command(0)
        command(1, 0, bits(2) >> 32)
        command(2, 0, bits(2) >> 32)
        command(3, kind=kind, stall=20)
        command(3)
        command(4)
    command(0)
    command(6, 134, 0xFFFFFFFF)
    command(1, 0, bits(1) >> 32)
    command(2, 0, bits(1) >> 32)
    command(3)
    command(4)
    command(5, 136)
    # Exercise every invalidation path after a cache hit, not only after a
    # fresh scan. Expected values/flags come from the unchanged C model.
    for rm in range(5):
        command(0)
        command(1, 0, bits(1) >> 32)
        command(2, 0, bits(1) >> 32)
        command(4, rm=rm)
        command(3, rm=rm)
        command(4, rm=rm)
        command(1, 0, bits(2) >> 32)
        command(3, rm=rm)  # operand-only load
        command(2, 0, bits(2) >> 32)
        command(4, rm=rm)
        command(3, rm=rm)
        command(6, 136, 31)
        command(4, rm=rm)
        command(5, 136)
        command(6, 134, 0)
        command(3, rm=rm)
        command(4, rm=rm)
        command(6, 135, 4)
        command(4, rm=rm)
        command(3, rm=rm)
        command(6, 135, 0)
        command(6, 67, 0x12345678)
        command(3, rm=rm)
        command(4, rm=rm)
        command(3, rm=(rm + 1) % 5)
        command(4, rm=(rm + 1) % 5)
        command(7, rm=1)
        command(3, rm=rm)
        command(4, rm=rm)
        command(0)
        command(4, rm=rm)
        command(3, rm=rm)
        for kind in (1, 2):
            command(4, rm=rm, kind=kind, stall=0)
            command(3, rm=rm)
            command(4, rm=rm)
    # Integer MAC/carry is independently checked with Python's unbounded integers.
    for carry in (0, 1, 0xFFFFFFFF):
        command(0)
        command(6, 139, carry)
        for i in range(2048):
            aa, bb, cc = (0xFFFFFFFF,)*3 if i % 17 == 0 else tuple(rng.getrandbits(32) for _ in range(3))
            start = i % 7 == 3
            value = aa * bb + cc + (0 if start else carry)
            assert command(7, aa, bb, cc=cc, rm=int(start)) == value & 0xFFFFFFFF
            carry = value >> 32
            assert command(5, 139) == carry
        # Float accumulation and integer carry have independent state.
        command(1, 0, bits(2) >> 32)
        command(2, 0, bits(3) >> 32)
        assert command(5, 139) == carry
        assert command(4) == bits(6) >> 32
        assert command(7, 3, 4, cc=5, rm=1) == 17
        carry = 0
        assert command(4) == bits(6) >> 32
        snapshot = [command(5, i) for i in range(140)]
        command(0)
        for index, value in enumerate(snapshot):
            command(6, index, value)
        assert command(5, 139) == carry
        assert command(4) == bits(6) >> 32
        command(0)
        assert command(5, 139) == 0
    for kind in (1, 2):
        command(7, 0xFFFFFFFF, 0xFFFFFFFF, cc=0xFFFFFFFF, kind=kind, stall=0)
        assert command(5, 139) == 0
    build = ROOT / "build/accumulator"
    build.mkdir(parents=True, exist_ok=True)
    vectors = build / "acc_vectors.txt"
    vectors.write_text("\n".join(lines) + "\n")
    exe = build / "acc_test.vvp"
    rtl = ROOT / "rtl/xc_acc_unit.sv"
    bench = build / "tb_acc.sv"
    bench.write_text(
        (ROOT / "tests/tb_acc.sv").read_text().replace("xc_acc_unit #", rtl.stem + " #")
    )
    if a.simulator == "verilator":
        generated = build / ("parallel" if a.parallel_multiplier else "serial")
        generated.mkdir(exist_ok=True)
        for path in generated.glob("Vacc*"):
            if path.suffix in (".cpp", ".h"):
                path.unlink()
        tool = os.environ.get("VERILATOR", "verilator_bin.exe" if os.name == "nt" else "verilator")
        subprocess.run(
            [
                tool,
                "--cc",
                "--main",
                "--timing",
                "--top-module",
                "tb_acc",
                "--prefix",
                "Vacc",
                "--Mdir",
                str(generated),
                "--timescale", "1ns/1ps",
                f"-GSERIAL_MUL={int(not a.parallel_multiplier)}",
                str(rtl),
                str(bench),
            ],
            check=True,
        )
        include = Path(os.environ["VERILATOR_ROOT"]) / "include"
        exe = generated / ("acc.exe" if os.name == "nt" else "acc")
        subprocess.run(
            [
                os.environ.get("CXX", "g++"),
                "-std=c++20",
                "-O2",
                "-pthread",
                "-DVL_TIME_CONTEXT",
                "-I" + str(generated),
                "-I" + str(include),
                "-I" + str(include / "vltstd"),
                *map(str, sorted(generated.glob("*.cpp"))),
                str(include / "verilated.cpp"),
                str(include / "verilated_threads.cpp"),
                str(include / "verilated_timing.cpp"),
                "-o",
                str(exe),
            ],
            check=True,
        )
        run_command = [str(exe)]
    else:
        subprocess.run(
            [
                "iverilog",
                "-g2012",
                "-s",
                "tb_acc",
                "-P",
                f"tb_acc.SERIAL_MUL={int(not a.parallel_multiplier)}",
                "-o",
                str(exe),
                str(rtl),
                str(bench),
            ],
            check=True,
        )
        run_command = ["vvp", str(exe)]
    run = subprocess.run(
        [*run_command, f"+vectors={vectors}"], capture_output=True, text=True, timeout=180
    )
    label = "parallel" if a.parallel_multiplier else "serial"
    (build / (label + ".log")).write_text(run.stdout + run.stderr)
    if run.returncode or "ACC_PASS" not in run.stdout:
        raise RuntimeError((run.stdout + run.stderr)[-3000:])
    timings = {}
    for op, cycles in re.findall(r"ACC op=(\d+) cycles=(\d+)", run.stdout):
        timings.setdefault(op, []).append(int(cycles))
    # A corrupted expected result must be rejected by the same harness.
    broken = lines[0].split()
    broken[5] = "00000001"
    bad = build / "acc_bad_vector.txt"
    bad.write_text(" ".join(broken) + "\n")
    negative = subprocess.run(
        [*run_command, f"+vectors={bad}"], capture_output=True, text=True, timeout=20
    )
    if negative.returncode == 0:
        raise AssertionError("Corrupted expected result was accepted")
    (build / (label + "_negative.log")).write_text(negative.stdout + negative.stderr)
    result = {
        "passed": True,
        "serial_multiplier": not a.parallel_multiplier,
        "simulator": a.simulator,
        "negative_control_rejected": True,
        "vector_cases": len(cases),
        "products": pairs_seen,
        "integer_products": 6144,
        "commands": len(lines),
        "cycles_by_op": {op: {"min": min(v), "max": max(v)} for op, v in timings.items()},
        "coverage": [
            "all five rounding modes",
            "special values",
            "full exponent range",
            "subnormals",
            "cancellation",
            "context save/restore",
            "malformed encodings",
            "response backpressure",
            "request gaps",
            "reset and flush during MAC and rounding",
            "count overflow",
            "unsigned integer MAC, full carry range and independent float state",
        ],
        "source_sha256": {
            p: hashlib.sha256((ROOT / p).read_bytes()).hexdigest()
            for p in [rtl.relative_to(ROOT).as_posix(), "tests/tb_acc.sv"]
        },
    }
    result["coverage"].append(
        "cached high-first/repeated reads; arithmetic/context/flag/mode/reset/flush invalidation"
    )
    result["source_sha256"]["tools/test_accumulator.py"] = hashlib.sha256(
        Path(__file__).read_bytes()
    ).hexdigest()
    name = label + ".json"
    out = build
    (out / name).write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
