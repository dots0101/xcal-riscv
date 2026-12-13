"""Guard sensitivity for the opaque callbacks. Record invalid widths as well."""

from mixed import d, valid, expr
from area import sha
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import json
import subprocess as sp
import sys


def test(k):
    m, i, b, g = k
    name = f"{m}-{i}-{b}-guard{g}"
    args = list(map(str, [i, b, 1, g, 12 if i == 8 and b == 128 else 2]))
    r = sp.run(
        [sys.argv[1], m + ".elf", *args], cwd=d, capture_output=True, timeout=1600
    )
    (d / (name + ".out")).write_bytes(r.stdout)
    (d / (name + ".log")).write_bytes(r.stderr)
    return (
        r.returncode == 0
        and b"exit=0 " in r.stderr
        and valid(json.loads(r.stdout), b, i)
    )


if __name__ == "__main__":
    assert sha(Path(sys.argv[1])) == (d / "runner.sha256").read_text()
    cases = [
        (m, i, b, g)
        for b in (128, 512)
        for i in range(len(expr))
        for m in "ft"
        for g in [8, 16 if i == 8 and b == 128 else 32]
    ]
    with ThreadPoolExecutor(6) as p:
        print("Meeting width", sum(p.map(test, cases)), len(cases))
