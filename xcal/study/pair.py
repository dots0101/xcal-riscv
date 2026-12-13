from pathlib import Path
import os, sys, zipfile, json, subprocess as sp, re, struct
from concurrent.futures import ThreadPoolExecutor
from fractions import Fraction as F

d = Path("build/candidate/mpfr").resolve()
d.mkdir(exist_ok=True, parents=True)
calc = Path(sys.argv[1]).resolve()
prefix = Path(sys.argv[2]).resolve()
z = zipfile.ZipFile("results/release/performance.zip")
ref = json.loads(z.read("build/final/public-iss/results.json"))["references"]
header = (
    z.read("build/final/public-t4/software/public_cases.h")
    .decode()
    .split("    {0, 0,")[0]
    + "};\n"
)
assert header.count(", NULL") == 54
(d / "short.h").write_text(header)


def measure(f):
    a = f.read_bytes()
    h = struct.unpack_from("<I", a, 28)[0]
    count = struct.unpack_from("<H", a, 44)[0]
    records = [struct.unpack_from("<8I", a, h + i * 32) for i in range(count)]
    return [sum(row[k] for row in records if row[0] == 1) for k in (4, 5)]


modes = ["genz", "xcal"]
for g in [4, 8, 12, 16, 24, 32, 48, 64]:
    label = "genz" if g == 48 else "g" + str(g)
    if g != 48:
        modes.append(label)
    sp.run(
        [
            os.environ["RISCV_CC"],
            "-O3",
            "-DGUARD=" + str(g),
            "-std=c11",
            "-march=rv32im_zicsr",
            "-mabi=ilp32",
            "-ffunction-sections",
            "-fdata-sections",
            "-ffp-contract=off",
            "-fno-fast-math",
            "-DXCAL_TRACK_HEAP",
            "-nostartfiles",
            "-Wl,--gc-sections",
            "-T" + str(calc / "linker.ld"),
            "-I" + str(prefix / "include"),
            "-I" + str(d),
            Path("study/genz.c"),
            "integrations/mycpu/start.S",
            calc / "syscalls.c",
            prefix / "lib/libmpfr.a",
            prefix / "lib/libgmp.a",
            "-lm",
            "-o",
            d / (label + ".elf"),
        ],
        check=True,
    )
(d / "public_cases.h").write_text(header)
sp.run(
    [
        os.environ["RISCV_CC"],
        "-O3",
        "-std=c11",
        "-march=rv32im_zicsr",
        "-mabi=ilp32",
        "-ffunction-sections",
        "-fdata-sections",
        "-ffp-contract=off",
        "-fno-fast-math",
        "-DXCAL_TRACK_HEAP",
        "-nostartfiles",
        "-Wl,--gc-sections",
        "-T" + str(calc / "linker.ld"),
        "-I" + str(d),
        "tests/benchmark_public.c",
        "integrations/mycpu/start.S",
        calc / "syscalls.c",
        "-Iinclude",
        "-Ivendor/libbf-2025-06-03",
        d.parent / "software/libxcal.a",
        "-lm",
        "-o",
        d / "xcal.elf",
    ],
    check=True,
)
sizes = [measure(d / "xcal.elf"), measure(d / "genz.elf")]
print("Xcal and MPFR PT_LOAD", sizes, flush=True)
(d / "sizes.json").write_text(json.dumps(sizes))


def task(pair):
    i, b, m = pair
    name = f"{b}_{i}"
    args = [str(i), str(b), "1"]
    p = sp.run(
        [calc / "small.exe", m + ".elf", "+output=" + m + name + ".out", *args],
        cwd=d,
        capture_output=True,
        timeout=240,
    )
    raw = (p.stdout + p.stderr).decode()
    (d / (m + name + ".log")).write_text(raw)
    if m.startswith("g") and m != "genz" and "CORE_RESULT exit=6 " in raw:
        return None
    assert p.returncode == 0 and "CORE_RESULT exit=0" in raw, (name, raw)
    out = json.loads((d / (m + name + ".out")).read_bytes())
    l, h = map(F, [out["lower"], out["upper"]])
    a, c = map(F, ref[name])
    assert l <= a <= c <= h and (h - l) * (2**b) <= min(abs(l), abs(h)), (name, out)
    return dict(
        method=m,
        index=i,
        bits=b,
        cycles=int(re.search(r"cycles=(\d+)", raw)[1]),
        heap=out["heap_high_water_bytes"],
        reference=ref[name],
        output=out,
    )


with ThreadPoolExecutor(6) as ex:
    rows = list(
        ex.map(task, [(i, b, m) for m in modes for b in [128, 512] for i in range(54)])
    )
(d / "results.json").write_text(json.dumps(rows, indent=1))
print("PASS", len(rows), sum(r is not None for r in rows))
