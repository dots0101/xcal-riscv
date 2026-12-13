"""Frozen source/evidence pairs are checked together, never against newer sources."""

from pathlib import Path
import hashlib, shutil, subprocess as sp, tempfile, sys, zipfile

root = Path(__file__).resolve().parents[1]


def unpack(archive, target, digest):
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError(archive)
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Duplicate archive member")
        for n in names:
            if not (target / n).resolve().is_relative_to(target):
                raise ValueError(n)
        z.extractall(target)


def historical():
    with tempfile.TemporaryDirectory() as tmp:
        tree = Path(tmp).resolve()
        unpack(
            root / "study/baseline.zip",
            tree,
            "3d4c92c10297a46ba40e49a718ebcdad403c82b5a0f8de8b8bc645ea1acf1565",
        )
        for f in (root / "results/release").glob("*.zip"):
            shutil.copyfile(f, tree / "xcal/results/release" / f.name)
        sp.run(
            [sys.executable, "tools/check_calculus.py"], cwd=tree / "xcal", check=True
        )


supplements = {
    "XACC-calculus.zip": "b51ec82d37b3746a68657baeb0fdd692851477c099dae2f7de373240f40af61f",
    "XACC-evidence.zip": "a6c55c69fe2bd3f3600fc1fea653a95909e08daa38f6d071121c896546b94729",
    "Xcal-1MiB.zip": "b83e3ab6f77c69d6b4fe370d156aab72cca2324b46ca985c9a1030ed023382c0",
    "Xcal-general-integrals.zip": "44a7bcf708fd2b60124bea2d553de47c42cd6c1ba3fb18087495bc4daca37027",
    "Xcal-layers.zip": "0f30748d40d7920541635ae20a7aa7ff4aea3cfb799ce7ef6656e92617c3dd81",
    "Xcal-MPFR.zip": "3f945ad0a7f08991a9b257aa5db99c6eae0462c3131130c2fe4a556a2a205d2a",
}


def extra():
    for name, digest in supplements.items():
        with tempfile.TemporaryDirectory() as tmp:
            tree = Path(tmp).resolve()
            unpack(root / "study/history" / name, tree, digest)
            q = sp.run([sys.executable, "check.py"], cwd=tree, capture_output=True)
            if q.returncode:
                raise RuntimeError((name, q.stderr[-360:]))
            print("Verified supplement", name, flush=True)


if __name__ == "__main__":
    extra()
    historical()
