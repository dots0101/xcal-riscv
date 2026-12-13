#!/usr/bin/env python3
"""Exercise the emitted AXI peripheral with independent arithmetic and stalled channels."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_acc import bits, oracle


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=ROOT / "build/ecosystem/model")
    parser.add_argument("--output", type=Path, default=ROOT / "build/axi-tests")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    lines = []

    def transfer(op, offset, value=0, strobes=15, response=0):
        lines.append(f"{op} {0x60000000 + offset:x} {value:x} {strobes:x} {response:x}")

    def write(offset, value, **kwargs):
        transfer("W", offset, value, **kwargs)

    def read(offset, value, **kwargs):
        transfer("R", offset, value, **kwargs)

    def context(index, value=None):
        write(0x24, index)
        if value is None:
            write(0, 3)
        else:
            write(0x28, value)
            write(0, 4)

    rng = random.Random(0xA41)
    # Byte enables, malformed transactions, and reset with an AW but no W.
    for offset in (8, 12, 16, 20, 36, 40, 44):
        value = 0
        for lane in range(4):
            byte = rng.randrange(256)
            write(offset, byte << (8 * lane), strobes=1 << lane)
            value |= byte << (8 * lane)
            read(offset, value)
        write(offset, 0, strobes=0)
        read(offset, value)
    for offset in (1, 0x30, 0x40):
        write(offset, 0, response=2)
        read(offset, 0, response=2)
    for command in (7, 8, 0x52, 0x10, 0x80):
        write(0, command, response=2)
    write(0, 0, strobes=1, response=2)
    transfer("A", 8)
    read(8, 0)
    floating = [
        [(bits(1e16), bits(1.0)), (bits(1.0), bits(1.0)), (bits(-1e16), bits(1.0))],
        [(1, bits(0.5))], [(0x7FEFFFFFFFFFFFFF, bits(2.0))],
        [(bits(float("inf")), bits(0.0))], [(bits(-0.0), bits(1.0))],
    ]
    floating += [[(rng.getrandbits(64), rng.getrandbits(64)) for _ in range(9)] for _ in range(24)]
    for pairs in floating:
        write(0, 0)
        for a, b in pairs:
            for offset, value in ((8, a & 0xFFFFFFFF), (12, a >> 32),
                                  (16, b & 0xFFFFFFFF), (20, b >> 32)):
                write(offset, value)
            write(0, 1)
        for mode in range(5):
            result, flags = oracle(pairs, mode)
            write(0, 2 | mode << 4)
            read(0x18, result & 0xFFFFFFFF)
            read(0x1C, result >> 32)
            read(0x20, flags)
        carry = 0
        for i in range(16):
            a, b, addend = [rng.getrandbits(32) for _ in range(3)]
            start = i % 4 == 0
            total = a * b + addend + (0 if start else carry)
            carry = total >> 32
            write(8, a)
            write(16, b)
            write(44, addend)
            write(0, 6 if start else 5)
            read(0x18, total & 0xFFFFFFFF)
            context(139)
            read(0x28, carry)
        # Integer START and carry updates preserve the entire floating sum.
        result, flags = oracle(pairs, 0)
        write(0, 2)
        read(0x18, result & 0xFFFFFFFF)
        read(0x1C, result >> 32)
    for index in range(140):
        value = rng.getrandbits(32)
        context(index, value)
        context(index)
        read(0x28, value)
    write(0x24, 140)
    write(0, 3, response=2)
    read(4, 2)
    write(0, 0)
    read(4, 0)
    vectors = args.output / "commands.txt"
    vectors.write_text("\n".join(lines) + "\n")
    include = Path(os.environ["VERILATOR_ROOT"]) / "include"
    driver = ROOT / "tools/test_axi_driver.cpp"
    executable = args.output / ("test-axi.exe" if os.name == "nt" else "test-axi")
    command = [os.environ.get("CXX", "g++"), "-O3", "-std=c++17", "-pthread",
        "-DVL_TIME_CONTEXT", "-I" + str(args.model), "-I" + str(include),
        "-I" + str(include / "vltstd"), str(driver),
        *map(str, sorted(args.model.glob("*.cpp"))), str(include / "verilated.cpp"),
        str(include / "verilated_threads.cpp"), "-o", str(executable)]
    with (args.output / "build.log").open("w") as log:
        subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
    process = subprocess.run([str(executable.resolve()), str(vectors.resolve())], capture_output=True, text=True, timeout=180)
    (args.output / "test.log").write_text(process.stdout + process.stderr)
    if process.returncode or "AXI_PASS" not in process.stdout:
        raise RuntimeError(process.stdout + process.stderr)
    bad = args.output / "bad.txt"
    bad.write_text("R 60000004 deadbeef f 0\n")
    negative = subprocess.run([str(executable.resolve()), str(bad.resolve())], capture_output=True, text=True, timeout=20)
    if negative.returncode == 0:
        raise AssertionError("Wrong expected AXI result was accepted")
    (args.output / "negative.log").write_text(negative.stdout + negative.stderr)
    report = dict(passed=True, commands=len(lines), floating_cases=len(floating),
        integer_products=16 * len(floating), context_words=140, negative_control_rejected=True,
        command=command, vector_sha256=digest(vectors), executable_sha256=digest(executable),
        sources={p.relative_to(ROOT).as_posix(): digest(p) for p in
            (Path(__file__), driver, ROOT / "tests/test_acc.py", ROOT / "rtl/xc_acc_unit.sv", ROOT / "rtl/xc_acc_axi.sv")})
    (args.output / "results.json").write_text(json.dumps(report, indent=2) + "\n")
    print("AXI_ALL_PASS", len(lines), flush=True)


if __name__ == "__main__":
    main()
