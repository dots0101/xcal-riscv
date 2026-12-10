# Xcal: exact binary64 numerical reductions on RV32

Xcal implements a full-range exact binary64 dot-product accelerator in a clocked RV32IM processor, with reusable matrix, calculus and sparse-solver applications. The December 10 refinement includes actual target execution, pinned CVFPU/xsum competitors, independent references and whole-CPU cost ablations.

The complete **1,138-unknown SuiteSparse power-system matrix solve** now takes **356,402,015 cycles**, versus **2,950,174,698** for guarded CVFPU TwoProduct/xsum with identical hardware scalar floating point: **8.28× faster**, with all 1,138 solution values bit-identical. The exact version costs **3.01% more cycles** than an independently optimized ordinary-FMA streaming solver. [The current result](docs/OPTIMIZED_APPLICATIONS.md) includes expansion-filter competitors, three exact-hardware ablations, full-CPU physical costs and complete input/ELF/output archives.

The reusable C solver also handles an **82,654-unknown thermal problem with its original RHS** on the host. Matrix/vector calculus, finite and improper integrals, Cauchy principal values, forward AD and target-side math remain available. [Engineering applications](docs/SPARSE_APPLICATIONS.md) distinguish host results from the actual clocked RISC-V runs.

The strongest measured exact-value alternative is the lazy length-2 expansion filter at **2,567,457,939 cycles**. The current V4 result is **7.20× faster than that best measured baseline**; the separate guarded-xsum comparison is 8.28×. All four lazy expansion lengths (1/2/4/8) have complete application results.

## Start here

| Document | Purpose |
|---|---|
| [Current engineering/architecture result](docs/OPTIMIZED_APPLICATIONS.md) | Full application ranking, V1–V4 ablation, scalar FPU, current physical costs |
| [目前版本的中文入門](docs/CURRENT_GUIDE_ZH_TW.md) | 先讀這份：專案在解決什麼、結果怎麼讀、每項貢獻怎麼解釋 |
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
# Then obtain the pinned SuiteSparse inputs as documented:
python tools/reproduce_optimized.py --physical
```

The target performs its own arithmetic. NumPy/SciPy/mpmath are independent host references. Both CUSTOM-1 and standard-load/store AXI access are implemented. The [2026 MyCPU-compatible peripheral](xcal/integrations/mycpu/README.md) is compiled through Chisel/firtool and tested as generated RTL; complete AXI applications run on the separate Xcal RV32IM platform with all custom decoders disabled. These are distinct from running a completed course CPU, and this core does not implement the complete standard RISC-V D extension.

## Historical material and attribution

The [December 6 report](docs/PROJECT_ZH_TW.md), [original README](xcal/README.md), archived binaries and earlier results remain available. `xcal/MANIFEST.sha256` describes the original ZIP snapshot; it is **not** a manifest of the current modified tree. Source and evidence bytes are preserved by `.gitattributes` so vendor/source SHA-256 checks are stable across checkouts.

AI assisted implementation, review and documentation. Exact accumulation, CVFPU, xsum, musl and LibBF are existing work; the report separates them from the new integration, implementation and experiments. Main-project code is [MIT licensed](LICENSE); third-party source licenses and pins remain in [vendor](xcal/vendor). An [email draft](docs/INSTRUCTOR_EMAIL_DRAFT.md) is provided for review only; no email was sent.
