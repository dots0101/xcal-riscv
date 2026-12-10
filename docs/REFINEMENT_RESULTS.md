> Historical experiment record. The [current English report](REPORT.md) and [中文入門](CURRENT_GUIDE_ZH_TW.md) provide the unified current result. Numerical tables below preserve their original experiment scope.

# Measured refinement results

This table preserves the first refinement stage. For the current scalar-FPU/V4 engineering application, stronger baselines and matched physical costs, see [the current report](OPTIMIZED_APPLICATIONS.md).

Final source revision, 2026-12-10 experiment. All numbers below come from the linked JSON receipts. Cycles are clocked RTL cycles; generic-cell counts are not physical area or energy.

## Complete application cycles

[Raw 64-run report](../xcal/results/refine/applications_core_verilator.json). `FAIL` marks a retained numerical-accuracy failure. Other entries meet the stated application tolerance; they do not all share the exact-dot contract.

| Application | Software exact | XACC | Sequential | Neumaier | xsum small | xsum large | CVFPU FMA | CVFPU + xsum |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Dot + cancellation | 669,632 | 483,963 | 744,578 **FAIL** | 1,009,497 | 710,910 | 767,892 | 481,313 **FAIL** | 616,866 |
| GEMM 8×8×16 | 2,054,403 | 562,907 | 1,604,344 | 2,645,351 | 1,774,157 | 4,056,127 | 529,659 | 1,306,225 |
| Finite-element mass matrix | 1,430,028 | 984,581 | 1,216,853 | 1,532,202 | 1,366,007 | 2,568,623 | 973,897 | 1,368,711 |
| Jacobian/divergence/curl | 106,628 | 92,800 | 93,315 | 96,109 | 99,574 | 131,460 | 92,535 | 106,936 |
| Endpoint beta integral | 14,039,654 | 13,756,420 | 14,150,264 | 14,607,036 | 14,136,599 | 14,515,420 | 13,751,756 | 14,036,323 |
| Cauchy PV exponential | 631,367 | 586,840 | 613,984 | 650,903 | 627,946 | 756,011 | 585,744 | 623,534 |
| Improper exponential moments | 8,237,198 | 6,731,968 | 7,791,926 | 9,289,185 | 8,344,488 | 12,552,091 | 6,702,533 | 8,071,015 |
| Heat equation, 31 unknowns | 36,089,373 | 20,212,347 | 25,275,935 | 30,620,982 | 29,107,851 | 64,044,927 | 19,755,293 | 28,035,556 |

The ordinary FMA is faster in these workloads, but fails the deliberately cancellation-sensitive dot. XACC is compared with guarded FMA+xsum when an exact numerical dot value is required. [Separate ECP5 place/route measurements](HARDWARE_INTEGRATION.md) establish a common 25 MHz internal-clock target, with the external-memory/board boundary stated there.

## Mesh scaling and numerical usefulness

[Raw mesh report](../xcal/results/refine/heat_scaling.json). Complete target assembly/solve, not only a dot microbenchmark.

| Unknowns | XACC cycles | FMA cycles | FMA+xsum cycles | Exact-competitor/XACC | Max discretization error, XACC | Iterations |
|---:|---:|---:|---:|---:|---:|---:|
| 31 | 20,212,347 | 19,755,293 | 28,035,556 | 1.387× | 0.000755499663 | 31 |
| 63 | 76,628,112 | 74,767,889 | 107,943,640 | 1.409× | 0.000188814648 | 63 |
| 127 | 298,006,900 | 290,522,528 | 423,218,095 | 1.420× | 4.71998965e-05 | 127 |

Halving mesh spacing reduces the manufactured-solution error by approximately four, as expected for the centered discretization. The independent discrete solve and true residual checks pass. This is a manufactured numerical-physics benchmark, not field data.

## Whole-processor cost ablation

[Raw same-frontend synthesis](../xcal/results/refine/core_synthesis_slang.json). Yosys/Slang/ABC generic hardware cells, excluding `$scopeinfo` metadata.

| Configuration | Hardware cells |
|---|---:|
| base | 20,139 |
| umac_only | 29,198 |
| legacy | 32,127 |
| acc_only | 43,046 |
| combined | 55,155 |
| fma_only | 44,512 |
| fma_legacy | 56,419 |

`combined` is the old six-instruction unit plus XACC; `fma_legacy` is the same old unit plus CVFPU. These match the application configurations. `acc_only` and `fma_only` exclude the legacy unit. Area excludes the external memory model. These are not post-route results or matched-frequency measurements.

The standalone XACC multiplier ablation uses a separate, internally matched native-Yosys frontend:

| XACC multiplier | Generic cells |
|---|---:|
| One 53×53 product | 34,857 |
| Four 27×27 partial products | 23,670 |

The serial version adds three cycles per ordinary nonzero product. Do not subtract these standalone counts from Slang whole-CPU counts.

## Original TODO closure: MP and legacy instructions

[MP receipt](../xcal/results/refine/mp_kernel.json), [legacy-range receipt](../xcal/results/refine/legacy_ranges.json).

| Precision | Base cycles | Full-Xcal cycles | UMAC-only cycles | Dynamic custom instructions |
|---:|---:|---:|---:|---:|
| 128 | 229,393 | 228,001 | 228,001 | 348 |
| 256 | 272,679 | 268,215 | 268,215 | 1,116 |
| 512 | 403,193 | 386,441 | 386,441 | 4,188 |

The MP workload parses two long decimal values, performs eight multiply/add iterations, and returns binary64. This bounds the claim: the old long MP integral/root workload was not rerun in RTL. Full and UMAC-only outputs/cycles match; their hardware costs differ.

| Legacy group | Cases | Saturated | Reference cycles | Custom cycles | Additional comparator |
|---|---:|---:|---:|---:|---|
| normal | 384 | 0 | 157,055 | 39,677 |  |
| rounding | 384 | 0 | 157,527 | 39,677 |  |
| saturating | 384 | 384 | 155,703 | 39,677 |  |
| sqrt | 256 | 0 | 684,391 | 32,573 | musl sqrt + exact integer correction: 308,171 |
| umac | 688 | 0 | 66,583 | 60,677 | UMAC-only: 60,677 |

These final legacy measurements include the expanded operation dispatch; earlier progress measurements used a smaller dispatch and therefore have different cycle totals. Inputs and final generated-program hashes are in the receipt.

## Is the extension actually executed?

[Instruction interpreter report](../xcal/results/refine/applications_emu.json); its output bytes and instret match the clocked core for all 48 supported pairs.

| Application | Executed CUSTOM-1 instructions |
|---|---:|
| Dot + cancellation | 526 |
| GEMM 8×8×16 | 2,240 |
| Finite-element mass matrix | 684 |
| Jacobian/divergence/curl | 9 |
| Endpoint beta integral | 793 |
| Cauchy PV exponential | 76 |
| Improper exponential moments | 3,036 |
| Heat equation, 31 unknowns | 13,105 |

See [final receipt checks](../xcal/results/refine/final_checks.json), [full report](REFINEMENT_REPORT.md), and [reproduction commands](REFINEMENT_REPRODUCE.md).
