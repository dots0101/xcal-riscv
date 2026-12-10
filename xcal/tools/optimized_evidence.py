"""Shared, checkout-independent readers for the optimized experiment receipts."""
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'results/optimized'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read(name):
    return json.loads((OUT / name).read_text())


def relative(path):
    """Convert a recorded build path to its repository-relative artifact name."""
    path = str(path).replace('\\', '/')
    if '/xcal/' in path:
        path = path.split('/xcal/', 1)[1]
    parts = Path(path).parts
    if Path(path).is_absolute() or ':' in path or '..' in parts:
        raise ValueError(f'Path is outside this checkout: {path}')
    return path


def sources(report):
    return {**report.get('sources', {}), **report.get('source_sha256', {})}


def executions(report):
    if 'stdout_sha256' in report:
        yield report
    yield from report.get('cpu_runs', [])
    # Physical runs have no binary stdout and are verified separately.
    yield from (r for r in report.get('runs', []) if 'stdout_sha256' in r)


def output_path(row):
    return relative(next(v[8:] for v in row['command'] if v.startswith('+output=')))


def elf_path(row):
    command = row.get('build_command')
    if command:
        return relative(command[command.index('-o') + 1])
    return str(Path(output_path(row)).with_suffix('.elf')).replace('\\', '/')
