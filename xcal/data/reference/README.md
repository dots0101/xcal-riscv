# Measured implementation pins

These files connect current source to executables retained from an earlier
measurement. They are development evidence; target applications do not load them.

* `cpu_build.json` and `cpu_sources.zip`: the 27 exact HDL, driver and builder
  source versions for the measured V13 CPU. The current CPU HDL is the selected
  generated implementation itself; `rtl/cpu_sources.json` lists its dependencies.
* `runner_sources.zip`: the 12 source versions used by the recorded official
  rv32emu/Chisel/AXI runner. Regenerated current HDL is checked byte for byte.
* `binary64_applications.json`: original software-exact output hashes for the
  eight applications replayed against the current installed library.

`tools/check_calculus.py` verifies these pins alongside current source,
executable hashes and raw output. The full historical experiments remain in
Git at `b4032e7d2b696028fc30cc491c06be194886ed3d`; `tools/run_historical.py`
exports that revision for its original audit.
