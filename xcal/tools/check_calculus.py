#!/usr/bin/env python3
"""Audit frozen and current evidence. Do not execute target binaries."""
from pathlib import Path
import argparse, sys, tempfile, json

if not __debug__:
    raise SystemExit("Run without -O")
root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root / "study"))
from history import unpack, historical, extra
from verify import audit, sha


def main():
    study = root / "study"
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--current", action="store_true", help="skip frozen historical experiments")
    parser.add_argument("--write", action="store_true", help="regenerate the seven comparison tables")
    options = parser.parse_args()
    if not options.current:
        historical()
        extra()
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp).resolve()
        unpack(
            study / "measurements.zip",
            path,
            (study / "measurements.sha256").read_text().strip(),
        )
        assert (path / "sources.json").read_bytes() == (
            study / "sources.json"
        ).read_bytes()
        for name, digest in json.loads((path / "sources.json").read_bytes()).items():
            assert sha(root / name) == digest, name
        audit(path, options.write)


if __name__ == "__main__":
    main()
