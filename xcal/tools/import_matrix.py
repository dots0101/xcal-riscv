#!/usr/bin/env python3
"""Convert user-supplied Matrix Market files, without NumPy/SciPy dependencies."""
import argparse
import hashlib
import json
from pathlib import Path
from prepare_sparse import convert


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("matrix", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--rhs", type=Path, required=True, help="Matrix Market real array column vector")
    a = p.parse_args()
    matrix = a.matrix.read_bytes()
    rhs = a.rhs.read_bytes()
    raw, (_, col, _, b) = convert(matrix, rhs)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_bytes(raw)
    report = {
        "n": len(b),
        "nnz": len(col),
        "rhs": "user supplied",
        "matrix_sha256": hashlib.sha256(matrix).hexdigest(),
        "rhs_sha256": hashlib.sha256(rhs).hexdigest(),
        "data_sha256": hashlib.sha256(raw).hexdigest(),
    }
    a.output.with_suffix(".json").write_text(json.dumps(report, indent=2) + "\n")
    print(json.dumps(report))


if __name__ == "__main__":
    main()
