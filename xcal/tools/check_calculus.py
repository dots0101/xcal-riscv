#!/usr/bin/env python3
"""Verify the published numerical and architecture measurements offline."""

import argparse
import json
from pathlib import Path
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / "study"
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(STUDY))
from test_borwein import check_table
from verify import audit, sha


def unpack(destination):
    archive = STUDY / "measurements.zip"
    if sha(archive) != (STUDY / "measurements.sha256").read_text().strip():
        raise ValueError("Measurement archive checksum mismatch")
    with zipfile.ZipFile(archive) as z:
        names = z.namelist()
        if len(set(names)) != len(names):
            raise ValueError("Duplicate archive member")
        for name in names:
            if not (destination / name).resolve().is_relative_to(destination):
                raise ValueError(name)
        z.extractall(destination)


def check_sources(path):
    contents = (path / "sources.json").read_bytes()
    assert contents == (STUDY / "sources.json").read_bytes()
    for name, digest in json.loads(contents).items():
        assert sha(ROOT / name) == digest, name


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--write", action="store_true", help="regenerate the seven comparison tables"
    )
    options = parser.parse_args()
    check_table(ROOT.parent / "docs/BORWEIN.csv")
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp).resolve()
        unpack(path)
        check_sources(path)
        audit(path, options.write)


if __name__ == "__main__":
    main()
