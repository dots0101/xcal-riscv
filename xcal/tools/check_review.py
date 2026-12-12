#!/usr/bin/env python3
"""Check current native calculus and separately pinned historical evidence."""
import argparse
import subprocess
import sys
from pathlib import Path

from run_historical import run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--current-only", action="store_true")
    args = parser.parse_args()
    if not args.current_only:
        status = run("tools/check_review.py")
        if status:
            raise SystemExit(status)
    subprocess.run([sys.executable, str(Path(__file__).with_name("check_calculus.py"))], check=True)


if __name__ == "__main__":
    main()
