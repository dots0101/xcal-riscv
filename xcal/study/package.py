"""Build a portable evidence archive from completed measurements. Run from xcal/."""

from pathlib import Path
import zipfile, json, shutil, sys, os, hashlib
from area import root, out, sha

d = root / "build/candidate"
here = root / "study"


def package():
    shutil.copyfile(out / "area.json", d / "area.json")
    for r in out.glob("*/seed?.json"):
        p = d / "routes" / r.parent.name / r.name
        p.parent.mkdir(exist_ok=True, parents=True)
        # Retain all clock domains and resource categories. Detailed path traces
        # are omitted to avoid duplicating millions of per-net pin names.
        raw = json.loads(r.read_bytes())
        p.write_text(json.dumps({k: raw[k] for k in ("fmax", "utilization")}, indent=1))
    files = [
        d / "iss/xcal.elf",
        d / "area.json",
        *sorted((d / "routes").glob("*/*.json")),
    ]
    for stem in (
        "public_modes",
        "calculus",
        "iss-test",
        "integrals",
        "roots",
        "heat_pipeline",
    ):
        files.append(d / (stem + ".json"))
    for sub in ("mpfr", "layers", "rtl", "small", "mixed", "public", "sparse"):
        for f in sorted((d / sub).glob("**/*" if sub == "sparse" else "*")):
            if not f.is_file():
                continue
            if f.suffix in [
                ".json",
                ".out",
                ".log",
                ".txt",
                ".mtx",
                ".xcsr",
                ".sha256",
            ] or (f.suffix == ".elf" and sub not in ["mixed", "public", "sparse"]):
                files.append(f)
    files = sorted(files)
    sources = [
        p
        for sub in [
            "src",
            "cmake",
            "include",
            "rtl",
            "study",
            "tests",
            "examples",
            "integrations",
        ]
        for p in (root / sub).rglob("*")
        if p.suffix
        in [".c", ".h", ".py", ".sv", ".ld", ".S", ".cpp", ".cmake", ".scala"]
    ]
    sources += [
        root / "CMakeLists.txt",
        root / "data/public_calculus.json",
        root / "tools/generate_constants.py",
        root / "tools/test_calculus.py",
    ]

    def key(f, parent):
        return f.relative_to(parent).as_posix()

    receipts = {key(f, root): sha(f) for f in sorted(sources)}
    (here / "sources.json").write_text(
        json.dumps(receipts, indent=1) + "\n", newline="\n"
    )
    name = here / "measurements.zip"
    with zipfile.ZipFile(
        name, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=7
    ) as z:
        hashes = {}
        for f in files:
            v = f.read_bytes()
            if f.name == "public_modes.json":
                obj = json.loads(v)
                for r in obj["results"]:
                    r["command"][0] = Path(r["command"][0]).name
                v = json.dumps(obj, indent=1).encode()
            if f.suffix != ".elf" and b"Users\\" in v:
                raise ValueError(f)
            z.writestr(key(f, d), v)
            hashes[key(f, d)] = hashlib.sha256(v).hexdigest()
        z.writestr("manifest.json", json.dumps(hashes))
        z.writestr("sources.json", (here / "sources.json").read_bytes())
    (here / "measurements.sha256").write_text(sha(name) + "\n", newline="\n")
    print("Evidence files", len(files), name.stat().st_size)


if __name__ == "__main__":
    package()
