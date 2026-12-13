import json
import re
import subprocess as sp
from fractions import Fraction as F


def task(case, model, d):
    name, b, mode = case
    cmd = (
        {
            "root": "root x^3-2 1 2",
            "gauss": "integrate exp(-x*x) 0 1",
            "diff": "differentiate exp(sin(x)) 0.125",
            "quad": "integrate 3/(2*x*x+3*x+7) -2 1",
        }[name].split()
        + [str(b)]
        + (["4"] if name == "diff" else [])
        + ["--both"]
    )
    key = f"{name}-{b}-{mode}"
    cpu = (
        model / {"soft": "software", "imac": "imac", "auto": "xacc"}[mode] / "core.exe"
    )
    run = sp.run(
        [
            cpu,
            mode + ".elf",
            "+output=" + key + ".out",
            "+memory_wait=0",
            "+max_cycles=8000000000",
            *cmd,
        ],
        cwd=d,
        capture_output=True,
        timeout=1600,
    )
    raw = (run.stdout + run.stderr).decode()
    (d / (key + ".log")).write_text(raw)
    assert run.returncode == 0 and "CORE_RESULT exit=0" in raw, (key, raw)
    result = json.loads((d / (key + ".out")).read_bytes())
    l, h = map(F, (result["lower"], result["upper"]))
    assert 0 <= ((h - l) * (2**b)) <= min(abs(l), abs(h), F(1))
    c = {k: int(v) for k, v in re.findall(r"(\w+)=(\d+)", raw)}
    assert mode not in ("imac", "soft") or c["xacc2"] == 0
    print(key, c["cycles"], c["xacc2"], c["xacc7"], flush=True)
    return dict(name=name, bits=b, mode=mode, arguments=cmd, result=result, counters=c)


def arb_bounds(n, b):
    from flint import arb, ctx

    ctx.prec = b + 256
    x = arb(1) / 8
    s, c = x.sin(), x.cos()
    if n == "root":
        y = arb(2).root(3)
    if n == "quad":
        u = arb(47).sqrt()
        y = 6 / u * ((7 / u).atan() + (5 / u).atan())
    if n == "diff":
        y = s.exp() * (c**4 - 6 * c * c * s + 3 * s * s - 4 * c * c + s)
    if n == "gauss":
        y = arb.pi().sqrt() * arb(1).erf() / 2
    return [str(a.fmpq()) for a in (y.lower(), y.upper())]
