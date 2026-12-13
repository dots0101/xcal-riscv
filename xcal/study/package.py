"""Build a portable evidence archive from completed measurements. Run from xcal/."""

from pathlib import Path
import hashlib
import json
import shutil
import zipfile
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
    # Sparse runs share the CLI executables. Refuse to archive mismatched runs.
    for mode in ("software", "scan", "exact", "xacc"):
        binary = "soft.elf" if mode == "software" else "auto.elf"
        assert sha(d / "sparse" / (mode + ".elf")) == sha(d / "rtl" / binary)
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
            "tools",
            "benchmarks",
        ]
        for p in (root / sub).rglob("*")
        if not {"build", "target", "__pycache__"}.intersection(p.relative_to(root).parts)
        and p.suffix in [".c", ".h", ".py", ".sv", ".ld", ".S", ".cpp", ".cmake", ".scala"]
    ]
    sources += [
        root / "CMakeLists.txt",
        root / "Makefile",
        root / "data/public_calculus.json",
        root / "data/controls.zip",
        root / "data/reference/binary64_applications.json",
        root / "data/quadpack.json",
        root / "data/gauss_rules.json",
        root / "requirements-test.txt",
    ]

    def key(f, parent):
        return f.relative_to(parent).as_posix()

    receipts = {key(f, root): sha(f) for f in sorted(sources)}
    (here / "sources.json").write_text(json.dumps(receipts, indent=1) + "\n", newline="\n")
    name = here / "measurements.zip"
    with zipfile.ZipFile(name, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=7) as z:

        def store(name, payload):
            # A second packaging of the same measurements must give the same SHA.
            entry = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            entry.create_system = 3
            z.writestr(entry, payload, compress_type=zipfile.ZIP_DEFLATED, compresslevel=7)

        hashes = {}
        for f in files:
            v = f.read_bytes()
            if f.name == "public_modes.json":
                obj = json.loads(v)
                for r in obj["results"]:
                    r["command"][0] = Path(r["command"][0]).name
                v = json.dumps(obj, indent=1).encode()
            if f.suffix != ".elf" and (b"Users\\" in v or b"Users/" in v):
                raise ValueError(f)
            store(key(f, d), v)
            hashes[key(f, d)] = hashlib.sha256(v).hexdigest()
        store("manifest.json", json.dumps(hashes))
        store("sources.json", (here / "sources.json").read_bytes())
    (here / "measurements.sha256").write_text(sha(name) + "\n", newline="\n")
    print("Evidence files", len(files), name.stat().st_size)


if __name__ == "__main__":
    package()
