#!/usr/bin/env python3
"""Archive the current official-ISS build and the sources named by its receipts."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", type=Path, default=ROOT / "build/ecosystem")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(os.environ.get("XCAL_ECOSYSTEM_RESULTS", ROOT / "results/replay")),
    )
    args = parser.parse_args()
    payload = {}
    for name in ("build", "applications", "files", "adaptive_target", "package"):
        path = args.output / (name + ".json")
        if not path.exists():
            continue
        for source, expected in json.loads(path.read_text()).get("sources", {}).items():
            raw = (ROOT / source).read_bytes()
            if digest(raw) != expected:
                raise ValueError(f"Receipt {name} belongs to different source bytes: {source}")
            payload[source] = raw
    for pattern in (
        "*.log",
        "runner.mk",
        "xcal-rv32*",
        "model/*.cpp",
        "model/*.h",
        "mycpu/build/generated/*.sv",
    ):
        for path in args.build.glob(pattern):
            if path.is_file():
                payload[path.relative_to(ROOT).as_posix()] = path.read_bytes()
    args.output.mkdir(parents=True, exist_ok=True)
    archive = args.output / "runner.zip"
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as stream:
        for name, raw in sorted(payload.items()):
            stream.writestr(name, raw)
    report = dict(
        archive_sha256=digest(archive.read_bytes()),
        artifacts={name: digest(raw) for name, raw in sorted(payload.items())},
    )
    (args.output / "runner.json").write_text(json.dumps(report, indent=2) + "\n")
    print("CURRENT_ECOSYSTEM_ARCHIVED", len(payload))


if __name__ == "__main__":
    main()
