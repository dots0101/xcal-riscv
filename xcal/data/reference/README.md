# Binary64 application reference

[binary64_applications.json](binary64_applications.json) contains one
SHA-256 digest per software-exact output of the eight application cases
in [refine_bench.c](../../examples/refine_bench.c). The
[rv32emu test](../../tools/test_ecosystem.py) checks the complete output
bytes against these digests on the host. The target receives no reference
values. The [experiment guide](../../study/README.md) describes the
separate numerical and processor measurements.
