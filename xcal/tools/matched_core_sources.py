"""Resolve a frozen HDL command using its relative, hash-pinned source map.

Receipts preserve their original absolute commands for audit. Rebuilds must
use the current checkout, including when moving Windows evidence to Linux.
"""
from pathlib import PurePosixPath


def matched_sources(root, receipt):
    result = []
    for argument in receipt['commands'][0]:
        normalized = argument.replace('\\', '/')
        if normalized.startswith('-') or PurePosixPath(normalized).suffix not in ('.v', '.sv'):
            continue
        matches = [p for p in receipt['sources'] if normalized == p or normalized.endswith('/' + p)]
        if len(matches) != 1:
            raise ValueError('HDL argument must map to exactly one pinned source: ' + argument)
        result.append(root / matches[0])
    if not result:
        raise ValueError('Frozen command contains no HDL sources')
    return result
