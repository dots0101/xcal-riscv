"""Shared target-profile paths and instruction-set checks for public programs."""

from pathlib import Path
import re
import subprocess

ISAS = ("rv32im", "rv32imfd")


def library_directory(root, isa, backend):
    assert isa in ISAS
    # Keep the published FD paths reproducible. IM gets a separate CMake cache.
    prefix = "rv32" if isa == "rv32imfd" else isa
    return root / ("build/library-" + prefix + "-" + backend)


def check_isa(elf, isa, compiler):
    suffix = ".exe" if str(compiler).endswith(".exe") else ""
    readelf = Path(compiler).with_name("riscv-none-elf-readelf" + suffix)
    attributes = subprocess.check_output([str(readelf), "-A", str(elf)], text=True)
    match = re.search(r'Tag_RISCV_arch: "([^"]+)"', attributes)
    assert match, ("Missing ELF ISA attributes", elf)
    actual = match[1]
    assert actual.startswith("rv32i"), (elf, actual)
    if isa == "rv32im":
        assert not re.search(r"_(?:a|c|f|d|v)\d", actual), (
            "Unsupported course ISA extension",
            elf,
            actual,
        )
    return actual
