#!/usr/bin/env python3
"""Replay this historical experiment at its measured source revision.

Current native calculus validation: tools/test_calculus.py.
Current hardware validation: tools/test_calculus_hardware.py.
"""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'tools'))
from run_historical import run

if __name__ == '__main__':
    raise SystemExit(run('tools/build_mp_kernel.py', sys.argv[1:]))
