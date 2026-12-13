"""Rebuild the three end-to-end T4 runs and the native fringe test."""

from area import root, out as model, sha
from cases import task, arb_bounds, F
import concurrent.futures as cf
import json
import os
import shutil
import subprocess as sp

if not __debug__:
    raise SystemExit("Run with assertions enabled")
base = root / "build/candidate"
d = base / "rtl"
d.mkdir(exist_ok=True, parents=True)
for backend, name in [("software", "soft"), ("custom1", "auto")]:
    shutil.copyfile(base / backend / "xcal.elf", d / (name + ".elf"))
cc = os.environ["RISCV_CC"]
common = [
    cc,
    "-O3",
    "-std=c11",
    "-march=rv32im_zicsr",
    "-mabi=ilp32",
    "-ffunction-sections",
    "-fdata-sections",
    "-fno-fast-math",
    "-ffp-contract=off",
    "-Iinclude",
    "-Isrc/internal",
    "-Iexamples",
    "-Ivendor/libbf-2025-06-03",
]
sp.run(
    common
    + [
        "-mcmodel=medany",
        "-ffreestanding",
        "-fno-builtin",
        "-fexcess-precision=standard",
        "-DXCAL_DOT_NATIVE=1",
        "-DXCAL_MP_ACC_SQUARE_CHUNKS=66",
        "-DXCAL_MP_ACC_PRODUCT_CHUNKS=66",
        "-include",
        "include/xc_mp.h",
        "-c",
        "src/reduction/xc_mp_acc.c",
        "-o",
        d / "imac.o",
    ],
    check=True,
)
sp.run(
    common
    + [
        "examples/xcal_tool.c",
        "examples/calculus_command.c",
        "integrations/mycpu/start.S",
        "integrations/rv32emu/syscalls.c",
        d / "imac.o",
        base / "custom1/libxcal.a",
        "-nostartfiles",
        "-Wl,--gc-sections",
        "-Tintegrations/mycpu/linker.ld",
        "-lm",
        "-o",
        d / "imac.elf",
    ],
    check=True,
)

sp.run(
    common
    + [
        "-DXCAL_DOT_NATIVE=1",
        "tests/test_split.c",
        "integrations/mycpu/start.S",
        "integrations/rv32emu/syscalls.c",
        base / "custom1/libxcal.a",
        "-nostartfiles",
        "-Wl,--gc-sections",
        "-Tintegrations/mycpu/linker.ld",
        "-lm",
        "-o",
        d / "boundary.elf",
    ],
    check=True,
)
sp.run(
    [model / "xacc/core.exe", "boundary.elf", "+output=boundary.out", "+memory_wait=0"],
    cwd=d,
    check=True,
    stdout=(d / "boundary.log").open("w"),
    stderr=sp.STDOUT,
)
assert "CORE_RESULT exit=0" in (d / "boundary.log").read_text()
(d / "binaries.json").write_text(
    json.dumps({f.name: sha(f) for f in d.glob("*.elf")}, indent=2)
)
sizes = (2048, 1536, 1024, 512, 256, 128)
jobs = [
    (n, b, m)
    for b in sizes
    for n in ("gauss", "diff", "quad", "root")
    for m in ("soft", "imac", "auto")
]
with cf.ThreadPoolExecutor(6) as p:
    rows = list(p.map(lambda k: task(k, model, d), jobs))
for s, i, a in zip(rows[::3], rows[1::3], rows[2::3]):
    assert s["result"] == i["result"] == a["result"]
    bounds = arb_bounds(s["name"], s["bits"])
    s["reference"] = bounds
    lo, hi = map(F, bounds)
    assert F(s["result"]["lower"]) <= lo <= hi <= F(s["result"]["upper"])
(d / "results.json").write_text(json.dumps(rows, indent=1))
