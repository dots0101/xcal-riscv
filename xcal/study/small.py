"""Build a size-optimized standard T4 client under a hard 1 MiB limit."""

from pathlib import Path
import subprocess as sp, os, sys, json, zipfile, hashlib, re, concurrent.futures as cf
from fractions import Fraction as F

d = Path("build/candidate/small").resolve()
d.mkdir(parents=True, exist_ok=True)
size = d / "size"
sp.run(
    [
        "cmake",
        "-S",
        ".",
        "-B",
        size,
        "-G",
        "Ninja",
        "-DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake",
        "-DXCAL_BACKEND=software",
        "-DCMAKE_BUILD_TYPE=MinSizeRel",
        "-DCMAKE_C_FLAGS_MINSIZEREL=-Os -DNDEBUG -flto",
    ],
    check=True,
)
sp.run(["cmake", "--build", size, "--parallel", "5", "--target", "xcal"], check=True)
src = Path.cwd()
model = Path(sys.argv[1]).resolve() / "model"
inc = Path(sys.argv[2]).resolve()
z = zipfile.ZipFile("results/release/performance.zip")
q = zipfile.ZipFile("results/release/calculus.zip")
ref = json.loads(z.read("build/final/public-iss/results.json"))["references"]


def put(n, s):
    (d / n).write_text(s)


def change(file, edits):
    s = Path(file).read_text()
    for a, b in edits:
        assert a in s
        s = s.replace(a, b)
    put(Path(file).name, s)


change(
    "integrations/mycpu/sim.cpp",
    [
        ("64u << 20", "1u << 20"),
        ("0x03f00000", "0x000ff000"),
        (
            "bool error = false;\n            core.io_dmem_resp_bits_rdata",
            'if(r.address>=0xd0000 && r.address<0xd1000) throw std::runtime_error("stack guard");\n            bool error = false;\n            core.io_dmem_resp_bits_rdata',
        ),
    ],
)
change(
    "integrations/mycpu/linker.ld",
    [("0x03f00000", "0x000ff000"), ("0x03000000", "0x000d0000")],
)
change("integrations/rv32emu/syscalls.c", [("48u * 1024u * 1024u", "0x000d0000u")])
(d / "libxcal.a").write_bytes((size / "libxcal.a").read_bytes())
(d / "public_cases.h").write_bytes(
    z.read("build/final/public-t4/software/public_cases.h")
)


def run(cmd):
    sp.run(list(map(str, cmd)), check=True)


def sim():
    run(
        [
            os.environ.get("CXX", "g++"),
            "-std=c++17",
            "-O3",
            "-pthread",
            "-DVL_TIME_CONTEXT",
            "-I" + str(model),
            "-I" + str(inc),
            "-I" + str(inc / "vltstd"),
            d / "sim.cpp",
            *sorted(model.glob("*.cpp")),
            inc / "verilated.cpp",
            inc / "verilated_threads.cpp",
            "-o",
            d / "small.exe",
        ]
    )


def build(name, files):
    run(
        [
            os.environ["RISCV_CC"],
            "-Os",
            "-flto",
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
            "-T" + str(d / "linker.ld"),
            "-I" + str(d),
            *files,
            "integrations/mycpu/start.S",
            d / "syscalls.c",
            "-Iinclude",
            "-Isrc/internal",
            "-Iexamples",
            "-Ivendor/libbf-2025-06-03",
            d / "libxcal.a",
            "-lm",
            "-o",
            d / (name + ".elf"),
        ]
    )


if "reuse" not in sys.argv:
    sim()
build("integrate", ["tests/benchmark_public.c"])
build("mixed", [d.parent / "mixed/client.c"])


def task(pair):
    i, b = pair
    args = [str(i), str(b), "1"]
    key = f"{b}_{i}"
    p = sp.run(
        [str(d / "small.exe"), "integrate.elf", "+output=" + key + ".out", *args],
        cwd=d,
        capture_output=True,
        timeout=1200,
    )
    raw = (p.stdout + p.stderr).decode()
    put(key + ".log", raw)
    assert p.returncode == 0 and "CORE_RESULT exit=0" in raw, (key, raw)
    out = json.loads((d / (key + ".out")).read_bytes())
    l, h = map(F, [out["lower"], out["upper"]])
    a, c = map(F, ref[key])
    assert l <= a <= c <= h and (h - l) * (2**b) <= min(abs(l), abs(h))
    count = int(re.search(r"cycles=(\d+)", raw)[1])
    print(key, count, flush=True)
    return dict(
        index=i,
        bits=b,
        cycles=count,
        heap=out["heap_high_water_bytes"],
        reference=ref[key],
        output=out,
    )


with cf.ThreadPoolExecutor(5) as ex:
    rows = list(ex.map(task, [(i, b) for b in (128, 512) for i in range(54)]))
put("results.json", json.dumps(rows, indent=1))
print("PASS", len(rows), max(x["heap"] for x in rows))


def general(i):
    from mixed import valid

    key = "mixed-" + str(i)
    p = sp.run(
        [
            d / "small.exe",
            "mixed.elf",
            "+output=" + key + ".out",
            "+max_cycles=5000000000",
            str(i),
            "128",
            "1",
        ],
        cwd=d,
        capture_output=True,
        timeout=1200,
    )
    put(key + ".log", (p.stdout + p.stderr).decode())
    assert p.returncode == 0 and b"CORE_RESULT exit=0" in p.stdout + p.stderr
    assert valid(json.loads((d / (key + ".out")).read_bytes()), 128, i)
    print("GENERAL_SMALL", i, flush=True)


with cf.ThreadPoolExecutor(5) as ex:
    list(ex.map(general, range(16)))
