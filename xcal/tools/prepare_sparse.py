#!/usr/bin/env python3
"""Convert a Matrix Market matrix/RHS to portable XCSR64 data, using stdlib only."""
import argparse, hashlib, json, math, struct, tarfile
from pathlib import Path


def lines(data):
    return (
        line.split()
        for line in data.decode("ascii").splitlines()[1:]
        if line.strip() and not line.lstrip().startswith("%")
    )


def convert(matrix, rhs=None):
    header = matrix.decode("ascii").splitlines()[0].lower().split()
    if (
        header[:3] != ["%%matrixmarket", "matrix", "coordinate"]
        or header[3] not in ("real", "integer")
        or header[4] not in ("symmetric", "general")
    ):
        raise ValueError("Expected real/integer coordinate symmetric/general Matrix Market")
    it = lines(matrix)
    n, m, entries = map(int, next(it))
    if n != m or not 0 < n <= 0xFFFFFFFF:
        raise ValueError("Expected nonempty square matrix with 32-bit indices")
    rows = [[] for _ in range(n)]
    for _ in range(entries):
        r, c, v = next(it)
        r, c, v = int(r) - 1, int(c) - 1, float(v)
        if not (0 <= r < n and 0 <= c < n and math.isfinite(v)):
            raise ValueError("Invalid matrix entry")
        rows[r].append((c, v))
        if header[4] == "symmetric" and r != c:
            rows[c].append((r, v))
    if next(it, None) is not None:
        raise ValueError("Extra matrix entries")
    ptr, col, val = [0], [], []
    for row in rows:
        row.sort()
        j = 0
        while j < len(row):
            k = j + 1
            while k < len(row) and row[k][0] == row[j][0]:
                k += 1
            col.append(row[j][0])
            val.append(math.fsum(v for _, v in row[j:k]))
            j = k
        ptr.append(len(col))
    if len(col) > 0xFFFFFFFF:
        raise ValueError("Too many nonzeros for XCSR64")
    if rhs is None:
        b = [1.0] * n
    else:
        if rhs.decode("ascii").splitlines()[0].lower().split() != [
            "%%matrixmarket",
            "matrix",
            "array",
            "real",
            "general",
        ]:
            raise ValueError("Expected a real array RHS")
        it = lines(rhs)
        if list(map(int, next(it))) != [n, 1]:
            raise ValueError("RHS shape differs from matrix")
        b = [float(v) for line in it for v in line]
        if len(b) != n or not all(map(math.isfinite, b)):
            raise ValueError("Invalid RHS values")
    raw = b"XCSR64\0\1" + struct.pack("<II", n, len(col))
    raw += struct.pack(f"<{len(ptr)}I", *ptr) + struct.pack(f"<{len(col)}I", *col)
    raw += struct.pack(f"<{len(val)}d", *val) + struct.pack(f"<{n}d", *b)
    return raw, (ptr, col, val, b)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--name", required=True)
    p.add_argument("--output", type=Path, required=True)
    p.add_argument("--header", type=Path)
    a = p.parse_args()
    with tarfile.open(a.archive, "r:gz") as t:
        matrix = t.extractfile(f"{a.name}/{a.name}.mtx").read()
        rhs_name = f"{a.name}/{a.name}_b.mtx"
        rhs = t.extractfile(rhs_name).read() if rhs_name in t.getnames() else None
    raw, (ptr, col, val, b) = convert(matrix, rhs)
    a.output.parent.mkdir(parents=True, exist_ok=True)
    a.output.write_bytes(raw)
    if a.header:
        code = [
            "/* Generated data only; all factorization/solving runs on the target. */",
            f"#define SPARSE_N {len(b)}u",
            f"#define SPARSE_NNZ {len(col)}u",
        ]
        for ctype, name, values in [
            ("size_t", "sparse_row", ptr),
            ("size_t", "sparse_col", col),
            ("double", "sparse_val", val),
            ("double", "sparse_rhs", b),
        ]:
            code.append(
                f"static const {ctype} {name}[]={{"
                + ",".join(v.hex() if isinstance(v, float) else str(v) for v in values)
                + "};"
            )
        a.header.write_text("\n".join(code) + "\n")
    receipt = {
        "archive_sha256": hashlib.sha256(a.archive.read_bytes()).hexdigest(),
        "matrix_sha256": hashlib.sha256(matrix).hexdigest(),
        "data_sha256": hashlib.sha256(raw).hexdigest(),
        "n": len(b),
        "nnz": len(col),
        "rhs": "original dataset RHS" if rhs else "benchmark b=ones (no physical load supplied)",
        "rhs_sha256": hashlib.sha256(rhs).hexdigest() if rhs else None,
    }
    a.output.with_suffix(".json").write_text(json.dumps(receipt, indent=2) + "\n")
    print(json.dumps(receipt))


if __name__ == "__main__":
    main()
