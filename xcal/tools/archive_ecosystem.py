#!/usr/bin/env python3
"""Preserve build inputs and simulator sources, including historical versions."""
import argparse, hashlib, json, os, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay"))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources-only",
        action="store_true",
        help="Add source versions while preserving an already archived runner and build logs",
    )
    args = parser.parse_args()
    archive = OUT / "build_sources.zip"
    previous = {}
    if archive.exists():
        with zipfile.ZipFile(archive) as z:
            previous = {name: z.read(name) for name in z.namelist()}
    wanted = {}
    for name in (
        "build",
        "applications",
        "files",
        "residual_validation",
        "residual_hardware",
        "package",
        "thermal_complete",
        "full_software",
        "full_hardware_comparison",
        "certificates",
        "clean_replay",
        "replay_counters",
        "1138_bus_residuals",
        "thermal1_residuals",
        "bcsstk18_residuals",
    ):
        path = OUT / (name + ".json")
        if not path.exists():
            continue
        for p, digest in json.loads(path.read_text()).get("sources", {}).items():
            wanted.setdefault(p, set()).add(digest)
    payload = {
        p: raw for p, raw in previous.items() if args.sources_only or p.startswith("sources/")
    }
    for path, versions in wanted.items():
        for digest in versions:
            raw = (ROOT / path).read_bytes() if (ROOT / path).exists() else b""
            if sha(raw) != digest:
                raw = next(
                    (
                        v
                        for k, v in previous.items()
                        if (k == path or k.endswith("/" + path)) and sha(v) == digest
                    ),
                    None,
                )
            if raw is None or sha(raw) != digest:
                raise ValueError("Cannot archive pinned source: " + path)
            payload["sources/" + digest + "/" + path] = raw
    for path in (
        "build/ecosystem/chisel.log",
        "build/ecosystem/firtool.log",
        "build/ecosystem/verilator.log",
        "build/ecosystem/runner-build.log",
        "build/ecosystem/link.log",
        "build/ecosystem/mycpu/build.sbt",
        "build/ecosystem/mycpu/project/build.properties",
    ):
        if not args.sources_only and (ROOT / path).exists():
            payload[path] = (ROOT / path).read_bytes()

    def write(name, payload):
        archive = OUT / (name + ".zip")
        with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
            for member, raw in sorted(payload.items()):
                z.writestr(member, raw)
        report = {
            "archive_sha256": sha(archive.read_bytes()),
            "artifacts": {p: sha(raw) for p, raw in payload.items()},
            "archiver_sha256": sha(Path(__file__).read_bytes()),
        }
        (OUT / (name + ".json")).write_text(json.dumps(report, indent=2) + "\n")

    write("build_sources", payload)
    if args.sources_only:
        print("ECOSYSTEM_SOURCES_ARCHIVED", len(payload))
        return
    paths = [p for p in (ROOT / "build/ecosystem/model").glob("*") if p.suffix in (".h", ".cpp")]
    paths += [ROOT / "build/ecosystem/runner.mk"]
    paths += [p for p in (ROOT / "build/ecosystem").glob("xcal-rv32*") if p.is_file()]
    write("runner", {p.relative_to(ROOT).as_posix(): p.read_bytes() for p in paths})
    print("ECOSYSTEM_BUILD_ARCHIVED", len(payload), "source versions and build records")


if __name__ == "__main__":
    main()
