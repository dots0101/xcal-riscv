# Hardware and matrix evidence

The [current report](../../../docs/REPORT.md) explains how these experiments
connect to the calculus library. Current calculus and public-benchmark receipts
are in [results/calculus](../calculus).

This directory preserves the selected V13 hardware, complete matrix applications,
physical seeds and alternative designs measured at b4032e7. The current
`tools/check_review.py` exports that revision and runs its original auditors,
then checks the current calculus archive. The selected RTL is shared by the
current integer-product and CPU experiments.

The [original experiment index](https://github.com/dots0101/xcal-riscv/blob/b4032e7d2b696028fc30cc491c06be194886ed3d/xcal/results/review/README.md)
identifies each JSON/ZIP pair, hardware alternative and comparison control.
