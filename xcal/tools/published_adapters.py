"""Read the exact superseded comparator bytes for historical evidence only.

This is not an approval of those implementations: their zero-sum defect is
documented and the current versions are checked by check_review.py.
"""
import hashlib
import json
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
ADAPTERS = {'tools/fma_adapter.c', 'tools/fpe_adapter.c', 'tools/fpe_lazy_adapter.c'}

def published_adapter(path, expected):
    if path not in ADAPTERS:
        return None
    receipt = json.loads((ROOT / 'results/review/before_fix_sources.json').read_text())
    archive = ROOT / 'results/review/before_fix_sources.zip'
    assert hashlib.sha256(archive.read_bytes()).hexdigest() == receipt['archive_sha256']
    assert receipt['sources'][path] == expected, ('Historical comparator version', path)
    with zipfile.ZipFile(archive) as z:
        raw = z.read(path)
    assert hashlib.sha256(raw).hexdigest() == expected
    return raw
