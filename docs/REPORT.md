# Xcal: native certified calculus and exact arithmetic on RISC-V

Xcal is an installed C library and command-line tool for real expression
evaluation, derivatives, finite and improper integrals, Cauchy principal values,
and bracketed roots. Numerical evaluation, error control and convergence
checks execute on RV32IM. The same library uses the project's XACC hardware
for sufficiently large integer products in multiprecision arithmetic.

The main measured advance is a compact native implementation with low setup
cost: across six 512-bit certified integrals, the tested FLINT 3.6.0 port needs
**1.16–13.87× as many cold-process RV32IM instructions as Xcal**. Linked
code and static data total **342,864 bytes versus 6,892,636 bytes**. FLINT wins
the repeated-call tests. The tables below include every case and distinguish
these operating conditions.

The original exact-reduction engineering applications remain available in the
same library. Their power-system and thermal results belong to the
[pinned matrix-era report](https://github.com/dots0101/xcal-riscv/blob/b4032e7d2b696028fc30cc491c06be194886ed3d/docs/REPORT.md).
Current calculus measurements are new executions of the revised source.

## 1. Reusable behavior and numerical contract

```sh
xcal eval 'exp(x)-1' 1e-100 128 --relative
xcal differentiate 'sin(x)*log(1+x)' 0.25 128 3 --both
xcal integrate 'exp(-x*x)' 0 1 128 --both
xcal integrate '1/sqrt(x)' 0 1 128 --both
xcal integrate 'sin(x)/x' 0 inf 128 --both
xcal pv 'exp(x)' -1 1 0 128 --both
xcal pv-infinity 'x/(1+x*x)' 128 --both
xcal root 'x^3-2' 1 2 128 --both
```

`pv NUMERATOR A B POLE` means the principal value of
`NUMERATOR(x)/(x-POLE)`. The numerator's removable divided difference is
handled automatically. `pv-infinity` means the symmetric limit over [-R,R].
Ordinary improper integration separately establishes convergence on each side.
Thus the ordinary whole-line integral of `x/(1+x*x)` is rejected, while its
symmetric principal value is zero. An interior pole is not silently converted
to an infinity principal value.

Successful certified operations return an interval [L,U] containing the
mathematical answer. For requested precision b and width W=U-L:

| Policy | Required width |
|---|---|
| Absolute | W ≤ 2⁻ᵇ |
| Relative | W ≤ 2⁻ᵇ min(|L|,|U|), with zero excluded, or exact [0,0] |
| Both | Both inequalities above |
| Mixed, the default | Both if zero is excluded; absolute otherwise |

The CLI exposes `--absolute`, `--relative`, and `--both`, and prints its
`accuracy_goal`. Width, rather than just midpoint error, is constrained.
Working precision increases when necessary. Decimal arguments are parsed
directly as directed intervals; cancellation can trigger higher-precision
reparsing. Output decimals round outward and are parsed back to verify the
printed accuracy contract.

The C interface preserves caller-supplied input uncertainty. It exposes
`xc_mp_context`, `xc_mp_interval`, `xc_expression`, and the enclosed operations
in [xc_enclosure.h](../xcal/include/xc_enclosure.h) and
[xc_expression.h](../xcal/include/xc_expression.h).
`context.accuracy = XC_MP_BOTH` selects both tolerances.
The installed [C example](../xcal/examples/enclosed_client.c) uses public
headers only. A context owns its expression and arithmetic caches; callers
destroy expressions before ending their context and use distinct contexts
across threads.

`--estimate` selects the earlier approximate API and labels its result
accordingly. Binary64 vector/matrix APIs remain useful estimates and exact
reductions; the new scalar enclosure contract does not silently extend to
every legacy vector algorithm.

Root finding accepts a bracket and returns an enclosure of a root. A
`unique_root` flag records whether uniqueness was proved. This API does not
enumerate all zeros of an arbitrary expression. Domain failure, an unavailable
tail proof, or exhaustion of the panel/iteration budget returns a nonzero
status instead of a success-shaped approximate answer. The CLI has a 4,096
panel budget; library callers choose their own budget.

## 2. Architecture and mathematical basis

There is one CMake-built `libxcal.a`, with software, CUSTOM-1 and AXI-MMIO
backend selections. Bundled libbf supplies arbitrary-precision primitives;
bundled musl supplies binary64 functions. Both compile into the target.
Newlib supplies target allocation and I/O. FLINT, SymPy and Python are used
for testing and comparison, never to answer an emulated target's numerical call.

The public multiprecision ABI uses 32-bit limbs on hosts and RV32. CMake keeps
the pinned vendor source intact and generates explicit portability fixes:
an integer-pointer adapter, defined copies of empty values, and an NTT choice
consistent with the limb width even when a host compiler enables AVX2.

| Component | Responsibility |
|---|---|
| `xc_expression.c` | Whitelisted expression parser and reusable expression graph |
| `xc_interval.c`, `xc_elementary.c` | Directed interval arithmetic and elementary enclosures |
| `xc_taylor.c`, `xc_special_interval.c` | Interval derivative coefficients and special functions |
| `xc_enclosure.c` | Global integration error control, evaluation, derivatives, roots and finite PV |
| `xc_analytic.c`, `xc_gauss.c` | Analytic-domain bounds and certified Gauss rules |
| `xc_tail.c` | Improper endpoint/tail bounds and infinity PV |
| `xc_mp_acc.c` | Exact multiprecision products through existing XACC hardware |
| `examples/calculus_command.c` | Shared command interface and checked decimal output |

### Finite integration

Every accepted panel has a proved remainder, in addition to arithmetic error.
For analytic expressions, a complex disk encloses the function and establishes
that the relevant branch is valid. A contained Bernstein ellipse gives the
Gauss remainder bound

`64 h M / [15 (rho²−1) rho^(2n−2)]`,

where h is panel half-width, M bounds the function on the ellipse and n is
the number of nodes. The implementation adapts the radius and chooses among
16, 24, 32, 48, 64, 96 and 128 nodes. This is an established Gauss bound,
documented with its assumptions in the
[FLINT integration algorithm notes](https://github.com/flintlib/flint/blob/main/doc/src/algorithms/ball-arithmetic/integration.md).
Interval Taylor integration supplies the alternative for supported expressions
that do not use this analytic path.

The adaptive controller checks the summed enclosure, including rounding.
Panel budgets share the global error allowance; they are refreshed as needed
when the number of panels grows. Assigning allowance only in proportion to
interval length proved unnecessarily expensive near algebraic endpoint
singularities. Equal shares restored the 512-bit `1/sqrt(x)` endpoint case
within the existing panel budget. Relative goals are tightened for small
answers, and unresolved zero-containing intervals cannot satisfy strict
relative accuracy.

The Gauss tables contain 2,304-bit node brackets and 2,048-bit weight brackets
as binary limb arrays. `tools/gauss_tables.py` verifies them using integer
Legendre-polynomial sign tests, derivative variation bounds and weight bounds.
The 408 disjoint root brackets establish completeness for the included rules;
the generated C bytes are checked against the certificate. mpmath is used only
when regenerating candidates, not by the certificate verifier or the target.

### Elementary functions and improper integration

The elementary layer reduces logarithms around cached `log(j/32)` values and
uses a bounded atanh series. Its arithmetic error, input interval width and
remaining series tail are included. For exponential and trigonometric point
evaluations, a correctly rounded lower result and one-ulp upper bound avoid a
second transcendental evaluation; interval extension uses explicit derivative
bounds. A bounded allocation cache reduces repeated small-limb allocations.
All caches are released by `xc_mp_end`.

Improper integration proves a majorant over the entire omitted tail or
endpoint interval. Supported structural families include polynomial/rational,
exponential decay, logarithmic/algebraic endpoints and specified oscillatory
forms. Oscillatory monomial-phase tails use substitution and repeated
integration by parts with an explicit remainder. Rational reciprocal
transformations can convert an infinite tail to a finite interval. Original
divisor-domain checks survive algebraic cancellation.

Finite PV integrates the regularized divided difference plus the exact
logarithmic correction, enclosing the pole value and derivatives. Infinite
PV pairs `f(x)+f(-x)` and proves convergence of that paired tail. Ordinary
one-sided behavior at the origin is still checked.

These are proofs for supported expression structures, not a decision procedure
for convergence of every possible elementary expression. More samples alone
never count as a tail proof.

## 3. Why the RISC-V hardware matters

The XACC circuit already represents an exact binary64 sum of products. A large
integer can be split into exactly representable 53-bit pieces. Scaling each
piece by 2⁻¹⁰²² keeps nonzero operands normal; the cross products then accumulate
without intermediate rounding. Reading the accumulator's integer words yields
the complete integer product. This reuses the same RTL for general
multiprecision arithmetic.

The current adapter accepts 1–63 32-bit words per operand, up to 2,016 input
bits, and returns every output word. Production dispatch uses a conservative
24-word minimum; smaller or larger products use the library's ordinary
multiplication paths. Full-CPU calibration measured the crossover near 16
words and increasing benefit at 20, 24, 32, 48 and 63 words. The production
threshold avoids relying on a marginal crossover measurement.

All 3,969 rectangular operand sizes were checked with random, all-ones, zero
and sparse patterns: **15,876 complete products**, each matching an independent
Python integer multiplication. These executions use official rv32emu with the
actual V13 Chisel/AXI peripheral. Complete calculus programs are additionally
executed on the clocked V13 CPU; CUSTOM-1 and software outputs must match byte
for byte.

## 4. Strong external comparison

The comparator is FLINT 3.6.0's certified `acb_calc_integrate`, linked with
GMP 6.3.0 and MPFR 4.2.2. Both programs are native RV32IM, built with GCC 15.2,
`-O3`, function/data sections and linker garbage collection, and run through
the same official rv32emu executable. FLINT's integrands are direct C callbacks;
Xcal includes its reusable expression evaluator. Both methods must contain a
much tighter independent reference enclosure and meet absolute and relative
width ≤ 2⁻ᵇ.

The RV32IM FLINT port excludes unused LLL routines requiring a floating-point
environment unavailable on this target. Generic-dispatch references to these
routines terminate with exit 77 if reached. No such guard was reached.
Integration algorithms are unchanged. This is an explicitly recorded
integration port, rather than a claim that every FLINT module was ported.

Cold cost includes process initialization, context/table setup, computation,
printing and teardown. Repeated-call cost is `(instructions for three calls −
instructions for one call)/2`, reusing each library's context and caches.
Results are not memoized. Ratios below are **FLINT instructions / Xcal
instructions**; greater than one favors Xcal.

FLINT's work precision is tuned separately for every integral/precision pair:
extra bits 4 through 16, plus 32 and 64, with a two-bit margin on its requested
relative goal and absolute radius tolerance. Each candidate is independently
checked against the same full-width contract. The fastest valid cold candidate
is selected and replayed for both one and three calls. The 180 tuning runs,
including failures to meet the requested width, are retained; their cost is
excluded in FLINT's favor. This replaces the earlier fixed 64-bit work margin.

| Integral | Bits | FLINT extra work bits | Cold ratio | Repeated-call ratio |
|---|---:|---:|---:|---:|
| exp(−x²), [0,1] | 128 | 6 | 1.055 | 0.105 |
| log(x), [0.5,2] | 128 | 8 | 1.281 | 0.194 |
| 1/(1+x²), [0,1] | 128 | 7 | 2.002 | 0.121 |
| sin(x²), [0,3] | 128 | 8 | 1.179 | 0.116 |
| 1/(1+25x²), [−1,1] | 128 | 7 | 0.489 | 0.141 |
| exp(sin(x)) log(1+x²), [0,1] | 128 | 7 | 0.305 | 0.091 |
| exp(−x²), [0,1] | 512 | 7 | 3.356 | 0.287 |
| log(x), [0.5,2] | 512 | 9 | 3.241 | 0.167 |
| 1/(1+x²), [0,1] | 512 | 8 | 13.873 | 0.235 |
| sin(x²), [0,3] | 512 | 9 | 4.947 | 0.355 |
| 1/(1+25x²), [−1,1] | 512 | 9 | 2.328 | 0.222 |
| exp(sin(x)) log(1+x²), [0,1] | 512 | 9 | 1.159 | 0.250 |

| Linked footprint | Xcal | FLINT port |
|---|---:|---:|
| Text, including read-only data | 340,812 B | 6,738,138 B |
| Initialized writable data | 2,052 B | 154,498 B |
| BSS | 396 B | 44,752 B |
| Text + initialized data | 342,864 B | 6,892,636 B |

The two executables have identical heap instrumentation. Peak heap growth
measures the maximum newlib program break above `_end`, including allocator
overhead and retained free memory. It excludes stack use and is not a live
object-size estimate.
The table uses the selected cold processes.

| 512-bit integral, same order as above | Xcal heap peak | FLINT heap peak |
|---|---:|---:|
| Gaussian | 124,528 B | 206,240 B |
| Logarithm | 185,968 B | 222,624 B |
| Cauchy | 165,488 B | 214,432 B |
| Fresnel | 206,448 B | 210,336 B |
| Runge | 185,968 B | 214,432 B |
| Dense composition | 190,064 B | 214,432 B |

This identifies the measured competitive advantage: compact deployment and
first-call certified computation at 512 bits, while retaining a general
expression interface. FLINT's repeated-call advantage remains a relevant
choice for long-running numerical services. These are workload-specific
comparative results, not a claim of universal superiority in numerical analysis.

The preceding development also tested Boost multiprecision Gauss–Kronrod and
tanh–sinh. Their estimates provide useful controls, but the rigorous FLINT
comparison is the primary evidence because it enforces the same enclosure
requirement. Large table-construction costs are separated from warm computation.

## 5. Complete clocked CPU results

The V13 CPU simulator was rebuilt from the pinned HDL sources for this replay
and is identified by its own build receipt. It runs the
same RV32IM application and library with either software or CUSTOM-1 products.
These numbers count complete CPU cycles; AXI peripheral clocks and rv32emu
instruction counts are not substituted for them.

| Workload | Software cycles | CUSTOM-1 cycles | Speedup |
|---|---:|---:|---:|
| Enclose cube root of 2, 1024 bits | 20,349,909 | 16,045,945 | 1.268× |
| Gaussian integral [0,1], 512 bits | 215,026,812 | 160,395,135 | 1.341× |
| PV exp(x)/x, [−1,1], 256 bits | 104,844,463 | 105,104,084 | 0.998× |
| Cauchy improper integral [0,∞), 256 bits | 186,651,510 | 187,319,926 | 0.996× |

All four software/hardware output pairs are byte-identical. The two 256-bit
cases mostly use products below the hardware threshold; eligibility checks
cost about 0.25% and 0.36% extra cycles. Their losses remain in the result.
Moving the small-product eligibility check inline reduced that overhead;
the 24-word hardware threshold remains conservative.

The hardware source is unchanged from the pinned V13 physical experiment.
Its complete CPU used 27,752 LUTs and passed the historical 25 MHz placement
and routing conditions. That resource result describes this particular CPU
and FPGA flow, not a board energy measurement or a new synthesis run.
The former 72.47% area headline against a parameterized Polkadot circuit is
not used as evidence of an architecture-wide SOTA claim.

## 6. Verification and reproduction

The [manifest](../xcal/results/calculus/manifest.json) and
[complete evidence archive](../xcal/results/calculus/evidence.zip) contain the
current source snapshot, executable bytes, outputs, references and receipts.

The host suite checks **299** results/rejections at 128, 256 and 512 bits
against independent FLINT/SymPy references. The full 128-bit suite also runs
as real RV32IM ELFs with both software and AXI backends: **113** results/rejections
per backend. It includes severe cancellation,
tiny nonzero relative answers, large absolute-accuracy answers, high-order
derivatives, improper and oscillatory tails, PVs, root uniqueness, malformed
input, invalid domains and divergent ordinary integrals.

Three C API contracts also run. The elementary contract contains **5,600**
checks against the upstream directed elementary algorithms at higher precision.
Installed-package consumers exercise scalar, vector and enclosed APIs.
The exact-integer Gauss verifier checks all **408** nodes and weights.
Linux CI builds with both GCC and Clang, tests explicit AVX2 host builds,
and runs the API contracts and calculus cases with AddressSanitizer and
UndefinedBehaviorSanitizer. A 4,096-bit exact product exercises the NTT path
that exposed the host limb-width mismatch.

```sh
cmake -S xcal -B xcal/build/library-host -DCMAKE_BUILD_TYPE=Release -DXCAL_BUILD_TESTS=ON
cmake --build xcal/build/library-host --parallel 4
ctest --test-dir xcal/build/library-host --output-on-failure
python -m pip install -r xcal/requirements-highprec.txt
python xcal/tools/test_calculus.py
python xcal/tools/gauss_tables.py
python xcal/tools/check_review.py
```

`check_review.py` first exports exact revision `b4032e7` and runs that
revision's original historical checkers without changing their source-identity
requirements. It then runs the current calculus checker. The latter hashes
current sources, archives and executables, rechecks every rational enclosure,
reconstructs all 15,876 integer products, verifies complete CPU output equality,
and binds each performance count to its execution log. Historical artifacts
are never relabeled as executions of current code.
The audit also rechecks all 180 FLINT precision candidates and verifies that
each selected baseline is the fastest valid measured candidate for that case.

Native target build and functional replay:

```sh
cmake -S xcal -B xcal/build/library-rv32im-software \
  -DCMAKE_TOOLCHAIN_FILE=cmake/rv32.cmake -DCMAKE_BUILD_TYPE=Release -DXCAL_BACKEND=software
cmake --build xcal/build/library-rv32im-software --parallel 4
python xcal/tools/test_calculus.py --exe xcal/build/library-rv32im-software/xcal.elf \
  --runner /path/to/xcal-rv32 --bits 128
```

Set `RISCV_CC` to the RV32 compiler. Build `library-rv32im-custom1` and
`library-rv32im-mmio` with the corresponding `XCAL_BACKEND` values. From `xcal/`,
`python tools/reproduce_ecosystem.py --rv32emu /path/to/dedicated-upstream`
prepares the pinned official checkout and builds the selected V13 Chisel/AXI
runner. It also runs the existing small numerical and file-interface checks.
That flow needs Java 21, sbt 1.13.1, Chisel 7.16.0, firtool 1.160.0, Verilator,
clang-format 20 and the native C/C++ toolchain. `JAVA`, `SBT_LAUNCH`, `FIRTOOL`,
`VERILATOR_ROOT` and `CLANG_FORMAT` can identify local installations.

`python tools/test_calculus_hardware.py build-core` rebuilds only the V13 CPU,
recovering its hash-pinned generated HDL without rebuilding old matrix
applications. A fresh simulator is identified by its own build receipt;
the source check permits only platform line-ending differences in generated HDL.

```sh
python xcal/tools/test_calculus_hardware.py all \
  --runner /path/to/xcal-rv32 --core /path/to/v13/core \
  --core-receipt xcal/results/replay/hardware/v13/v13_build.json
```

To rebuild the competitor, run the pinned dependency recipe from `xcal/` in
Linux or MSYS2. The compiler toolchain must include newlib and be on `PATH`.

```sh
bash tools/build_calculus_competitor.sh
python tools/benchmark_calculus.py all --cc riscv-none-elf-gcc \
  --flint-prefix build/calculus-competitors/rv32-installed --flint-without-lll \
  --runner /path/to/xcal-rv32
```

The comparison tool saves complete stdout/stderr, ELF files, compiler commands,
library hashes, source snapshots, references, all cold/warm records and heap
measurements. Development dependency versions are pinned in
`requirements-highprec.txt`. They are not runtime package dependencies.

## 7. Current course and contribution scope

The [2026 project page](https://hackmd.io/@sysprog/arch2026-projects) requires a
demonstrable comparative advance, public English report/development log and
reproducible source, with materials and demonstration before January 19, 2027.
It also requires a personally voiced illustrated video of at least 25 minutes
and an AI-agent defense recording of at least 20 minutes.

The [current architecture assignment](https://hackmd.io/@sysprog/2026-arch-homework3)
centers Chisel 7, RV32, MyCPU, AXI and verification with rv32emu/Verilator.
Xcal connects to that stack through its existing generated Chisel AXI
peripheral and genuine RV32IM execution. The separate clocked V13 CPU is
explicitly identified when reporting complete CPU performance.

Instructor-edited [FIR](https://hackmd.io/@sysprog/BkjGdD4xme),
[GQA](https://hackmd.io/@sysprog/BkOA-0Ug7g) and
[INT8 accelerator](https://hackmd.io/@sysprog/HJtzg8VlXe) project pages provide
useful standards: frozen numerical contracts, strong actual competitors,
matched conditions, complete outputs, resource costs and end-to-end execution.
Those specifications are not evidence that every listed student has already
completed the advertised result.

The contribution is the implemented combination: a reusable native enclosure
engine, compact independently checked quadrature tables, controlled precision
and tail handling, a multiprecision adapter reusing the existing RISC-V exact
accumulator, and complete comparisons exposing both wins and losses. The
mathematical methods and upstream arithmetic libraries are attributed above.
AI assisted implementation, testing and documentation; the user must understand
and explain the design in their own recorded presentation and defense.
