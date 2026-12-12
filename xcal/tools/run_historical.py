#!/usr/bin/env python3
"""Execute an old evidence tool against its exact measured source revision.

The export is isolated under build/. Historical numerical results are never
checked against, or relabeled as results of, the current calculus implementation.
"""
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile

ROOT = Path(__file__).resolve().parents[1]
REVISION = "b4032e7d2b696028fc30cc491c06be194886ed3d"
ALLOWED = {
    "tools/check_review.py",
    "tests/test_mp.py",
    "tools/bench_mp_cache.py",
    "tools/bench_mp_newton.py",
    "tools/build_mp_kernel.py",
}


def run(script, arguments=()):
    if script not in ALLOWED:
        raise ValueError("Not an approved historical entry point: " + script)
    base = (ROOT / "build/historical").resolve()
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="review-", dir=base) as temporary:
        directory = Path(temporary).resolve()
        if not directory.is_relative_to(base):
            raise ValueError("Historical export escaped its workspace")
        archive = directory / "source.tar"
        with archive.open("wb") as output:
            subprocess.run(
                ["git", "archive", "--format=tar", REVISION],
                cwd=ROOT.parent,
                stdout=output,
                check=True,
            )
        checkout = directory / "checkout"
        checkout.mkdir()
        with tarfile.open(archive) as source:
            source.extractall(checkout, filter="data")
        print("HISTORICAL_REVISION", REVISION, script, flush=True)
        return subprocess.call(
            [sys.executable, str(checkout / "xcal" / script), *arguments], cwd=checkout / "xcal"
        )


if __name__ == "__main__":
    if len(sys.argv) < 2:
        raise SystemExit("Usage: python tools/run_historical.py SCRIPT [arguments]")
    raise SystemExit(run(sys.argv[1], sys.argv[2:]))
