"""Execute the CLI tables in docs/EXAMPLES.md without invoking a shell."""

import argparse
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path
import re
import shlex
import subprocess

GUIDE = Path(__file__).resolve().parents[2] / "docs/EXAMPLES.md"


def check(exe, command, expected):
    args = shlex.split(command)
    assert args[0] == "xcal"
    run = subprocess.run([exe, *args[1:]], text=True, capture_output=True, timeout=60)
    if expected.startswith("exit "):
        assert run.returncode == int(expected.split()[1]) and not run.stdout.strip(), command
        return

    assert run.returncode == 0, (command, run.stderr)
    result = json.loads(run.stdout)
    if "--estimate" in args:
        assert result["guarantee"] == "estimate"
        lo = hi = Fraction(result["value"])
    else:
        assert result["guarantee"] == "enclosure"
        lo, hi = Fraction(result["lower"]), Fraction(result["upper"])
    if args[1] == "root":
        assert result["unique_root"]
    shown = Decimal(expected)
    if re.fullmatch(r"-?\d+", expected):
        assert lo <= int(expected) <= hi, command
    else:
        half_unit = Fraction(10) ** shown.as_tuple().exponent / 2
        center = Fraction(shown)
        assert center - half_unit <= lo <= hi <= center + half_unit, command


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Run with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    exe = parser.parse_args().exe.resolve()
    rows = [
        row for row in GUIDE.read_text(encoding="utf-8").splitlines() if row.startswith("| `xcal ")
    ]
    assert rows
    for row in rows:
        command, expected = re.match(r"\| `([^`]+)` \| `([^`]+)` \|", row).groups()
        check(exe, command, expected)
    print("DOCUMENTED_EXAMPLES_PASS", len(rows))
