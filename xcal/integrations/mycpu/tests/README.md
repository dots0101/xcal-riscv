# Upstream regression tests

The patches complete the pinned MyCPU/bootcamp baseline so its original
tests can elaborate. They also apply the T4 changes used by this project.
The production synthesis files remain under `../src/main/scala`; these
patches reconstruct the course test environment and are never compiled by
the Xcal hardware builder. `XaccSpec.scala` adds R4 forwarding, register
aliasing, canceled commands and exact-cancellation tests to the original
test suites. Original specifications and expected outputs are unchanged.

Use fresh checkouts of the revisions in `../sources.json`:

```sh
git clone https://github.com/sysprog21/ca2026-mycpu build/test-mycpu
git -C build/test-mycpu checkout cac8a96ce4a35c8754f85b6d3858fe428bfb78c3
git clone https://github.com/sysprog21/chisel-bootcamp build/test-bootcamp
git -C build/test-bootcamp checkout 1fdc4d1b0071a67e7951dac286b1531c902bd652
python tools/test_mycpu_upstream.py \
  --mycpu build/test-mycpu --bootcamp build/test-bootcamp
```

Commands are relative to `xcal/`. Linux with the pinned Java, sbt, Chisel,
firtool, Verilator and RISC-V compiler versions is the portable test
environment. The reported Windows runs used adaptations to ChiselSim's
process transport and compiler paths; they did not change generated
circuits, test assertions or expected results.
