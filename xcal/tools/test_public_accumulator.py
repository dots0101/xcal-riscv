#!/usr/bin/env python3
"""Characterize the pinned public FP64 datapath against exact values and flags."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from benchmark_exact import vectors
from build_cpu import digest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))
from test_acc import oracle


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "build/final/public-accumulator")
    args = parser.parse_args()
    out = args.output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    wrapper = out / "polka.sv"
    wrapper.write_text('''module polka(input wire clk,rst_n,clear,valid,sat,
        input wire [2:0] rmode, input wire [63:0] a,b,
        output wire [63:0] y, output wire inexact,underflow,overflow,invalid);
      polkadot #(.EXP(11),.MAN(52),.GUARD(32),.FN(0)) arithmetic(.*);
    endmodule
''')
    source = ROOT / "benchmarks/polkadot/polkadot.v"
    generated = out / "generated"
    command = [os.environ.get("VERILATOR", "verilator_bin.exe" if os.name == "nt" else "verilator"),
               "--cc", "--top-module", "polka", "--prefix", "Vpolka", "-Wno-fatal",
               "--Mdir", str(generated), str(wrapper), str(source)]
    with (out / "verilator.log").open("w") as log:
        subprocess.run(command, check=True, stdout=log, stderr=subprocess.STDOUT)
    include = Path(os.environ["VERILATOR_ROOT"]) / "include"
    exe = out / ("polka.exe" if os.name == "nt" else "polka")
    compile_command = [os.environ.get("CXX", "g++"), "-std=c++17", "-O2", "-pthread",
                       "-I"+str(generated), "-I"+str(include), "-I"+str(include/"vltstd"),
                       str(ROOT/"tools/polkadot_driver.cpp"), *map(str,generated.glob("*.cpp")),
                       str(include/"verilated.cpp"),str(include/"verilated_threads.cpp"),"-o",str(exe)]
    with (out / "compile.log").open("w") as log:
        subprocess.run(compile_command,check=True,stdout=log,stderr=subprocess.STDOUT)
    cases = vectors()
    inputs = out / "inputs.txt"
    inputs.write_text("".join(str(len(row))+"\n"+"".join(f"{a:016x} {b:016x}\n" for a,b in row) for row in cases))
    output = out / "outputs.txt"
    subprocess.run([str(exe),str(inputs),str(output)],check=True)
    actual = [tuple(int(x,16) for x in line.split()) for line in output.read_text().splitlines()]
    expected = [oracle(row,mode) for row in cases for mode in range(5)]
    if len(actual) != len(expected):
        raise ValueError("Incomplete public datapath output")
    value_differences = []
    flag_differences = []
    for i,(a,b) in enumerate(zip(actual,expected)):
        if a[0] != b[0]:
            value_differences.append(dict(case=i//5,mode=i%5,actual=f"{a[0]:016x}",expected=f"{b[0]:016x}"))
        if a[1] != b[1]:
            flag_differences.append(dict(case=i//5,mode=i%5,actual=a[1],expected=b[1]))
    report = dict(complete=True,cases=len(cases),roundings=len(expected),source_sha256=digest(source),
                  command=command,compile_command=compile_command,executable_sha256=digest(exe),
                  input_sha256=digest(inputs),output_sha256=digest(output),
                  value_differences=value_differences,flag_differences=flag_differences)
    (out/"results.json").write_text(json.dumps(report,indent=2)+"\n")
    print("PUBLIC_ACCUMULATOR",len(expected),"values",len(value_differences),"flags",len(flag_differences),flush=True)


if __name__ == "__main__":
    main()
