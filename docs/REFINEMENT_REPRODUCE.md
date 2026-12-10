# Reproducing the December 10 refinement

Run commands from `xcal/`. Rebuild libraries; the original repository contains historical binaries that are not portable across operating systems. Do not use them as fresh build inputs.

## Tools used for the published receipts

* Python 3.14; mpmath 1.3.0, NumPy 2.5.5, SciPy 1.16.3.
* Host GCC/G++ 16.2.0 (MSYS2 UCRT64); xPack RISC-V GCC 15.2.0-1.
* OSS CAD Suite 2026-12-09: Icarus 14 development, Verilator 5.055 development (`v5.054-582-g3b026d650`), Yosys 0.71+220 (`0717fcbab`) with `read_slang`.
* Vendor source pins and SHA-256 lists are in `vendor/*/manifest.json`; licenses remain alongside sources.

Equivalent Linux installations should use their native tool names. The Windows commands and simulator builds were exercised; a clean Linux replay of this refinement has not been performed. A different compiler/frontend version can change cycles, code layout or generic gate counts even when numerical outputs agree.

Set `RISCV_CC`, `RISCV_AR`, `RISCV_NM` to the installed cross-tool names or absolute paths. Set `CC`, `AR`, `NM`, `CXX` for native tools, and `VERILATOR_ROOT` to the installation's `share/verilator` directory. `iverilog`, `vvp` and `yosys` must be discoverable. The suite's DLL directory is needed on Windows; an incompatible compiler DLL found earlier in PATH can make a tool exit without output. Prefer absolute cross-tool paths, and use a coherent native DLL environment for the C++ simulator.

```sh
python -m pip install -r requirements-refinement.txt
python tools/reproduce_refinement.py --synthesis
```

This command rebuilds host and target math, runs independent numerical/RTL tests, compiles 64 target application variants and short multiprecision kernels, builds four clocked Verilator simulators, measures applications and heat scaling, runs CPU tests and synthesis, then checks current source hashes and output parity. It needs a C++ compiler, disk space for generated simulation/netlist files, and time for hardware synthesis. It does not fetch executable toolchains or send data externally.

To inspect already-published receipts without rebuilding:

```sh
python tools/check_refinement.py
```

To repeat one measurement after building:

```sh
python tools/test_core.py build/refine/app7_native.elf --simulator verilator --enable-xacc --json results/refine/heat_repeat.json
python tools/run_refine.py --rtl --simulator verilator --cases 7 --modes native,fma,fma_xsum
```

The second command replaces the aggregate application report with its requested subset. Run the full reproduction command before using `check_refinement.py` or publishing the complete suite again. Raw stdout is binary; use the JSON reports to inspect values and counts.

## Evidence boundaries

`applications_core_verilator.json` is the final 64-run clocked benchmark. `applications_emu.json` contains architectural instruction counts, not cycle estimates. `heat_scaling.json` is the separate three-mesh comparison. `core_synthesis_slang.json` is the same-frontend seven-configuration cost comparison. `synthesis.json` compares the two XACC multiplier configurations with the same native Yosys frontend; do not directly subtract counts across frontends.

`applications_core.json` and `simulator_parity.json` document the earlier pre-review candidate. They establish the simulator calibration for that candidate, not a second complete Icarus replay of all final code. Final Icarus reset/stall/trap tests and unchanged-RTL unit tests are recorded separately. Earlier files outside `results/refine/` remain historical unless identified in the development log as freshly rerun.

The recorded `passed` field does not mean every weak baseline meets the numerical contract: the sequential and plain-FMA cancellation failures are retained with `numerical_tolerance_passed: false`. The suite requires its exact backends to meet the numerical thresholds.

No simulator invocation substitutes Python, SciPy or mpmath for target arithmetic. Host wall-clock simulation time is diagnostic only; reported cycles come from the RTL processor's counter.
