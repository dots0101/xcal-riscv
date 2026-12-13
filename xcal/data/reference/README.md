# Binary64 application reference

`binary64_applications.json` records software-exact outputs for eight complete
binary64 applications. The current installed library is replayed through the
official RISC-V/AXI integration and compared with these full-output hashes.
The reference is development evidence; target applications do not load it.

Current MyCPU, RTL, physical-design and numerical evidence is packaged under
`results/release/`. `tools/check_calculus.py` checks its source bindings and
independently recomputes numerical certificates.
