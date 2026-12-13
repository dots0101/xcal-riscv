"""Read guest status even when a simulator maps all errors to host status 1."""

import re


def target_exit(returncode, stderr, runner):
    if not runner:
        return returncode
    match = re.search(r"(?:CORE_RESULT|XCAL_RV32) exit=(\d+)", stderr)
    if not match:
        raise ValueError("Runner did not report the target exit status: " + stderr)
    return int(match[1])
