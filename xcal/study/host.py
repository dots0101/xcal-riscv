"""Native checks against independent high-precision references."""

from pathlib import Path
import os
import subprocess as sp
import sys

d = Path("build/candidate")
suffix = ".exe" if os.name == "nt" else ""


def exe(n):
    return d / "host" / (n + suffix)


for n, prog, args in [
    ("calculus", "xcal", []),
    ("heat_pipeline", "heat-pipeline", []),
    ("public_modes", "xcal", ["--split-exe", exe("split-integral")]),
    ("integrals", "xcal", ["--pieces", exe("piecewise-integral")]),
    ("roots", "xcal", []),
]:
    sp.run(
        [
            sys.executable,
            "tools/test_" + n + ".py",
            "--exe",
            exe(prog),
            *args,
            "--output",
            d / (n + ".json"),
        ],
        check=True,
    )
