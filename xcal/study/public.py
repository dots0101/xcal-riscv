"""Rerun the 63 frozen cases. Give FLINT 61 analytic cases plus its original quadrature."""

from area import root, sha
from pathlib import Path
import json, zipfile, subprocess as sp, sys, os, concurrent.futures as cf, re
from fractions import Fraction as F

d = root / "build/candidate/public"
d.mkdir(exist_ok=True, parents=True)
z = zipfile.ZipFile("results/release/performance.zip")
prefix = "build/final/public-iss/"
base = json.loads(z.read(prefix + "results.json"))
manifest = json.loads(Path("data/public_calculus.json").read_bytes())
assert sha(Path("data/public_calculus.json")) == base["corpus_sha256"]


def build(lib):
    for k in ("public_cases.h", "public_flint_callbacks.h"):
        (d / k).write_bytes(z.read(prefix + k))
    cc = os.environ["RISCV_CC"]
    stats = {}
    for mode in ("x", "a"):
        target = d / (mode + ".elf")
        cmd = [
            cc,
            "-O3",
            "-std=c11",
            "-march=rv32im",
            "-mabi=ilp32",
            "-ffunction-sections",
            "-fdata-sections",
            "-ffp-contract=off",
            "-fno-fast-math",
            "-DXCAL_TRACK_HEAP",
            "-nostartfiles",
            "-Wl,--gc-sections",
            "-Tintegrations/rv32emu/linker.ld",
            "-I" + str(d),
            "tests/benchmark_public" + ("_analytic" if mode == "a" else "") + ".c",
            "integrations/rv32emu/start.S",
            "integrations/rv32emu/syscalls.c",
        ]
        if mode == "a":
            cmd += [
                "-DUSE_FLINT",
                "-I" + str(lib / "include/flint"),
                "-I" + str(lib / "include"),
                "tests/flint_unused_lll.c",
                *[lib / "lib" / n for n in ("libflint.a", "libmpfr.a", "libgmp.a")],
            ]
        else:
            cmd += [
                "-Iinclude",
                "-Ivendor/libbf-2025-06-03",
                d.parent / "iss/libxcal.a",
            ]
        sp.run(cmd + ["-lm", "-o", target], check=True)
        sz = (
            sp.check_output(
                [Path(cc).with_name(Path(cc).name.replace("gcc", "size")), target],
                text=True,
            )
            .splitlines()[-1]
            .split()[:3]
        )
        stats[mode] = dict(sha=sha(target), size=list(map(int, sz)))
    (d / "build.json").write_text(json.dumps(stats, indent=2))


def measure(mode, i, b, n, g):
    key = f"{mode}-{i}-{b}-{n}-{g}"
    dst, log = (d / (key + x) for x in (".out", ".log"))
    p = sp.run(
        [sys.argv[2], mode + ".elf", *map(str, (i, b, n, g, 2))],
        cwd=d,
        capture_output=True,
        timeout=5000,
    )
    dst.write_bytes(p.stdout)
    log.write_bytes(p.stderr)
    if p.returncode or b"exit=0 " not in p.stderr or not p.stdout:
        return None
    v = json.loads(p.stdout)
    l, h = map(F, (v["lower"], v["upper"]))
    rl, rh = map(F, base["references"][f"{b}_{i}"])
    if (
        l <= rl <= rh <= h
        and (h - l) * 2**b <= min(abs(l), abs(h))
        and (l * h > 0 or l == h == 0)
    ):
        return int(re.search(rb"instructions=(\d+)", p.stderr)[1])


def job(k):
    mode, i, b, n = k
    if mode == "x":
        val = measure(mode, i, b, n, 16)
        print(k, val, flush=True)
        return bool(val)
    trials = [(measure("a", i, b, 1, g), g) for g in manifest["flint_guards"]]
    ok = [t for t in trials if t[0]]
    if not ok:
        print("FAILED", k, flush=True)
        return False
    _, guard = min(ok)
    warm = measure(mode, i, b, 3, guard)
    print(k, guard, warm, flush=True)
    return bool(warm)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if sys.argv[1] == "build":
        build(Path(sys.argv[2]))
        raise SystemExit
    assert sha(Path(sys.argv[2])) == base["runner_sha256"]
    jobs = [
        ("x", i, b, n)
        for b in (512, 128)
        for i in reversed(range(63))
        for n in (1, 3)
        if n == 1 or i not in (56, 62)
    ]
    jobs += [("a", i, b, 1) for b in (512, 128) for i in range(63) if i not in (56, 62)]
    with cf.ThreadPoolExecutor(7) as pool:
        results = list(pool.map(job, jobs))
    print("COMPLETE", sum(results), len(results))
    assert all(results)
