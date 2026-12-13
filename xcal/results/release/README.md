# Release evidence

Run `python tools/check_calculus.py` from `xcal/`. The audit reads these
archives without executing their binaries. `index.json` binds each artifact
and the current source tree with SHA-256.

| Archive | Contents |
|---|---|
| `calculus.zip` | Four-backend functional, integration, root and heat results; tested libraries and programs |
| `performance.zip` | Complete general/analytic FLINT comparisons, exact-software variants, raw counters, public source fixtures and executable equivalence checks |
| `hardware.zip` | MyCPU build receipts, protocol/upstream tests, complete CPU runs, mapped netlists and all placement reports |
| `applications.zip` | Official rv32emu/AXI build, full public matrix solutions, exact row certificates, binary64 applications and installed-package checks |

File paths inside the archives preserve the layout used by the reproduction
tools. Windows executables belong to the measured environment; Linux users
can audit their outputs directly and rebuild native simulators with
`tools/reproduce_release.py`. The source fixtures retain their upstream
licenses. Large matrix runs retain the exact program that executed them,
with byte-level binding to the current solver objects.
