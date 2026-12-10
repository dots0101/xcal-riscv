# Xcal: exact binary64 numerical reductions on RV32

Xcal implements a full-range exact binary64 dot-product accelerator in a clocked RV32IM processor, with reusable matrix, calculus and sparse-solver applications. The December 10 refinement includes actual target execution, pinned CVFPU/xsum competitors, independent references and whole-CPU cost ablations.

A complete 127-unknown variable-conductivity heat solve uses **298,006,900 cycles**, compared with **423,218,095 cycles** for CVFPU FMA plus guarded TwoProduct/xsum. Both full CPU configurations meet a **25 MHz internal-clock constraint after ECP5 placement/routing in three seeds**. XACC uses **11,902 LUT resources / 12 DSPs**, versus **12,976 / 17** for CVFPU. Plain FMA is slightly faster when globally exact accumulation is unnecessary. The [hardware report](docs/HARDWARE_INTEGRATION.md) gives all resource costs, direct exact-dot comparisons and the external-memory/board measurement boundary.

## Start here

| Document | Purpose |
|---|---|
| [English technical report](docs/REFINEMENT_REPORT.md) | Problem, contribution, contracts, application and competitor boundaries |
| [Measured results](docs/REFINEMENT_RESULTS.md) | Tables generated from actual numerical/RTL/synthesis receipts |
| [Physical and integration results](docs/HARDWARE_INTEGRATION.md) | Same-device place/route, public exact-dot RTL, AXI applications and generated Chisel tests |
| [從零開始的中文講解](docs/REFINEMENT_ZH_TW.md) | CPU、浮點、精確內積、瑕積分、主值、矩陣、貢獻與展示 |
| [Reproduction](docs/REFINEMENT_REPRODUCE.md) | Pinned tool/source versions and rebuild commands |
| [Development and review log](docs/REFINEMENT_DEVLOG.md) | Findings, fixes, validation and remaining gates |
| [2026 requirements comparison](docs/REFINEMENT_REQUIREMENTS.md) | Course and FIR/GQA/INT8 specifications compared with Xcal |
| [Presentation and live defense outline](docs/DEMO_AND_DEFENSE.md) | Evidence-based 27-minute speaking plan and defense prompts, aligned to the December 10 requirements |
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

The target performs its own arithmetic. NumPy/SciPy/mpmath are independent host references. Both CUSTOM-1 and standard-load/store AXI access are implemented. The [2026 MyCPU-compatible peripheral](xcal/integrations/mycpu/README.md) is compiled through Chisel/firtool and tested as generated RTL; complete AXI applications run on the separate Xcal RV32IM platform with all custom decoders disabled. These are distinct from running a completed course CPU, and this core does not implement the complete standard RISC-V D extension.

## Historical material and attribution

The [December 6 report](docs/PROJECT_ZH_TW.md), [original README](xcal/README.md), archived binaries and earlier results remain available. `xcal/MANIFEST.sha256` describes the original ZIP snapshot; it is **not** a manifest of the current modified tree. Source and evidence bytes are preserved by `.gitattributes` so vendor/source SHA-256 checks are stable across checkouts.

AI assisted implementation, review and documentation. Exact accumulation, CVFPU, xsum, musl and LibBF are existing work; the report separates them from the new integration, implementation and experiments. Main-project code is [MIT licensed](LICENSE); third-party source licenses and pins remain in [vendor](xcal/vendor). An [email draft](docs/INSTRUCTOR_EMAIL_DRAFT.md) is provided for review only; no email was sent.
