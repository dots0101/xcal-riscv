"""First call vs incremental cost of two more calls. Rerun the entire cohort."""

from mixed import d, expr, valid
from area import out, sha
import concurrent.futures as cf
import json
import subprocess as sp
import sys
from pathlib import Path

if not __debug__:
    raise SystemExit("Run with assertions enabled")


def run(k):
    m, i, b, n = k
    stem = f"{m}-{i}-{b}-{n}"
    binary = m + ".elf"
    log = d / (stem + ".log")
    dst = d / (stem + ".out")
    guard = 32 if m in "ft" and i == 8 and b == 128 else 16
    args = list(map(str, [i, b, n, guard, 12 if guard == 32 else 2]))
    if m in "rh":
        model = out / ("software" if m == "r" else "xacc") / "core.exe"
        cmd = [
            model,
            binary,
            "+memory_wait=0",
            "+max_cycles=10000000000",
            "+output=" + dst.name,
            *args,
        ]
    else:
        cmd = [sys.argv[1], binary, *args]
    p = sp.run(cmd, cwd=d, capture_output=True, timeout=2000)
    if m not in "rh":
        dst.write_bytes(p.stdout)
    log.write_bytes(p.stderr + (p.stdout if m in "rh" else b""))
    ok = (
        p.returncode == 0
        and b"exit=0 " in log.read_bytes()
        and dst.exists()
        and valid(json.loads(dst.read_bytes()), b, i)
    )
    print(stem, ok, flush=True)
    return ok


if __name__ == "__main__":
    if sys.argv[1] == "rtl":
        jobs = [(m, i, 128, 1) for i in range(len(expr)) for m in "rh"]
    else:
        jobs = [
            (m, i, b, n)
            for b in (512, 128)
            for i in range(len(expr))
            for m in "sfto"
            for n in (1, 3)
            if n == 1 or m != "o"
        ]
        (d / "runner.sha256").write_text(sha(Path(sys.argv[1])))
    with cf.ThreadPoolExecutor(6) as pool:
        results = list(pool.map(run, jobs))
    print(sum(results), len(jobs))
    assert all(results)
