# Correct original-guard controls

This stage fixes the cancellation restart bug and retains the original conservative range guard. All five software methods completed the full solve and all three complete residual workloads. All nine configurations passed the 640-case target contract test.

These results remain eligible when selecting the fastest valid software result for each workload. The zero-aware guard in the parent directory is faster on thermal boundary zeros but has a small overhead on ordinary nonzero inputs; neither variant is silently discarded.

The first four complete solve records were preserved. FPE8 was subsequently compiled from the same frozen original-guard source and run on the same hashed CPU/FPU, completing the set. `solve.json` identifies that completion, and its archive includes the additional build inputs and driver. No interrupted execution is counted as a result.
