# Refinement evidence

The current aggregate reports are `applications_core_verilator.json` (64 runs), `applications_emu.json` (48 instruction-model runs), `heat_scaling.json` (nine clocked mesh runs), `core_synthesis_slang.json` (seven same-frontend configurations), and `final_checks.json`.

`synthesis_logs.zip` contains the complete raw synthesis logs, compressed without changing their contents. The old `acc_synthesis.log` entry is an initial exploratory run; the final standalone comparisons use `acc_synthesis_serial.log` and `acc_synthesis_parallel.log`. Final whole-CPU logs are `cpu_synthesis_*.log`.

`applications_core.json`, individual `app*_core.json`, and `simulator_parity.json` document the earlier pre-review Icarus calibration. Final application reports are the `*_verilator.json` files. Do not label the historical calibration as a full Icarus replay of the final software.

Per-run absolute build paths identify the original Windows checkout; rebuild commands use paths relative to `xcal/`. These paths do not need to exist to inspect numerical results.
