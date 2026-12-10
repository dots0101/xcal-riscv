# Xcal: exact binary64 numerical reductions on RV32

Xcal implements a full-range exact binary64 dot-product accelerator in a clocked RV32IM processor, with reusable matrix, calculus and sparse-solver applications. The December 10 refinement includes actual target execution, pinned CVFPU/xsum competitors, independent references and whole-CPU cost ablations.

A complete 127-unknown variable-conductivity heat solve uses **298,006,900 cycles**, compared with **423,218,095 cycles** for CVFPU FMA plus guarded TwoProduct/xsum. Same-flow generic synthesis gives **55,155 vs 56,419 hardware cells** for the corresponding complete-core configurations. Plain FMA is slightly faster when globally exact accumulation is unnecessary. These results do **not** establish physical timing/energy, global SOTA, or instructor acceptance.

## Start here

| Document | Purpose |
|---|---|
| [English technical report](docs/REFINEMENT_REPORT.md) | Problem, contribution, contracts, application and competitor boundaries |
| [Measured results](docs/REFINEMENT_RESULTS.md) | Tables generated from actual numerical/RTL/synthesis receipts |
| [從零開始的中文講解](docs/REFINEMENT_ZH_TW.md) | CPU、浮點、精確內積、瑕積分、主值、矩陣、貢獻與展示 |
| [Reproduction](docs/REFINEMENT_REPRODUCE.md) | Pinned tool/source versions and rebuild commands |
| [Development and review log](docs/REFINEMENT_DEVLOG.md) | Findings, fixes, validation and remaining gates |
| [2026 requirements comparison](docs/REFINEMENT_REQUIREMENTS.md) | Course and FIR/GQA/INT8 specifications compared with Xcal |
| [HackMD report](https://hackmd.io/@dots0101/SydAbk7lXg) | Public reading version |
| [XACC ISA](xcal/XACC_SPEC.md) | Exact-dot state, rounding, flags, custom instructions and context |
| [Numerical API](xcal/include/xc_vector.h) | Matrix products, vector integration, AD and sparse PCG |
| [Raw refinement evidence](xcal/results/refine) | Independent numerical tests, 64 clocked application runs, mesh sweep and cost ablations |

## Build and verify

With the documented compilers and hardware tools installed:

```sh
cd xcal
python -m pip install -r requirements-refinement.txt
python tools/reproduce_refinement.py --synthesis
```

The target performs its own arithmetic. NumPy/SciPy/mpmath are independent host references, not substitutes for RISC-V execution. This is a custom integer-register extension on RV32IM, not a complete RV32D processor or a completed course-Chisel-MyCPU port.

## Historical material and attribution

The [December 6 report](docs/PROJECT_ZH_TW.md), [original README](xcal/README.md), archived binaries and earlier results remain available. `xcal/MANIFEST.sha256` describes the original ZIP snapshot; it is **not** a manifest of the current modified tree. Source and evidence bytes are preserved by `.gitattributes` so vendor/source SHA-256 checks are stable across checkouts.

AI assisted implementation, review and documentation. Exact accumulation, CVFPU, xsum, musl and LibBF are existing work; the report separates them from the new integration, implementation and experiments. Main-project code is [MIT licensed](LICENSE); third-party source licenses and pins remain in [vendor](xcal/vendor). An [email draft](docs/INSTRUCTOR_EMAIL_DRAFT.md) is provided for review only; no email was sent.
