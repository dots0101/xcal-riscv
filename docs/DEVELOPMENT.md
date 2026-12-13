# Xcal development log

[Architecture](ARCHITECTURE.md) · [Numerical methods](NUMERICS.md) ·
[Measurements](REPORT.md) · [Reproduction](REPRODUCE.md)

Xcal began with high-precision calculus on RISC-V. A second application,
solving sparse systems, led to a shared arithmetic unit. Calculus needs
long integer products. Sparse rows need dot products that preserve small
residuals after cancellation. Both can use the same multiplier.

This log follows the Git history. OpenAI Codex assisted with implementation,
debugging, experiment automation, analysis and documentation. Cycle counts
come from processor simulation. Clock estimates come from FPGA place and route.

## 6–10 December 2026

### Why carry the whole product?

Consider a one-row system with $b=1$, $a=1+2^{-52}$ and a proposed
solution $x=1-2^{-52}$. Rounding $ax$ to binary64 gives 1. Subtracting
it from $b$ then gives zero, although the true residual is

$$
b-ax=1-(1+2^{-52})(1-2^{-52})=2^{-104}.
$$

The [file regression](../xcal/tools/test_file_workflow.py) asks for a
componentwise backward error below $10^{-33}$. The checker must reject
that answer. An exact sum of already rounded products would still lose
the residual. Xcal retains the complete product through accumulation and rounds
only at readout.

The [early implementation](https://github.com/dots0101/xcal-riscv/commit/5e8b648)
paired software reductions with a hardware accumulator. An
[AXI adapter](https://github.com/dots0101/xcal-riscv/commit/ed2d77e)
let rv32emu run whole applications against clocked RTL. The interpreter
counts guest instructions and peripheral clocks separately. The later
T4 experiments measure complete pipeline cycles.

## 11 December 2026

### Testing matrix products under cancellation

For a matrix product, each output has a simple reference value. Form every
product of the binary64 inputs exactly, add them as integers at a common
binary scale, then round the result once to nearest with ties to even.

$$
C_{ij}=\operatorname{RN}_{64}\left(\sum_k A_{ik}B_{kj}\right).
$$

The [matrix experiment](https://github.com/dots0101/xcal-riscv/blob/b4032e7d2b696028fc30cc491c06be194886ed3d/xcal/results/review/blas_accuracy.json)
used four [Grading the BLAS input families](https://github.com/Reference-LAPACK/grading-the-BLAS/tree/92cc7c553e4b67f695b013e074feb5b19749ae14),
dimensions 32 and 64, and six scales. Joint permutations of the inner
dimension preserve the mathematical dot product. They expose any dependence
on summation order. The [integer reference](https://github.com/dots0101/xcal-riscv/blob/b4032e7d2b696028fc30cc491c06be194886ed3d/xcal/tools/check_blas_accuracy.py)
checks every entry.

The original experiment used a V13 AXI prototype alongside host and
RV32IM software. Its results concern accuracy on these sizes. CPU cycle
comparisons below use the course's MyCPU T4.

## 12 December 2026

### From evaluating expressions to checking integrals

An expression may be well defined at all sampled points and still have
a singularity between them. Xcal uses interval arithmetic to check
domains, bounds omitted terms and checks the width of the printed
decimal interval. The API offers a separate estimate mode.

Rational power substitutions remove some algebraic endpoint singularities
when the transformed integrand and Jacobian satisfy the required bounds.
For logarithmic weights, moment formulas integrate the singular factor
directly. When no primitive applies, the integrator can subdivide the
interval or increase the order of a bounded quadrature rule.

[Enclosure work](https://github.com/dots0101/xcal-riscv/commit/6318c21) ·
[Weighted integrals](https://github.com/dots0101/xcal-riscv/commit/55546cb)

### Checking a saved sparse solution

The solver writes every component of the solution. The verifier reads
the saved vector and checks it against the original rows. For the public
systems the acceptance criterion is

$$
\eta=\max_i\frac{|b_i-\sum_j A_{ij}\hat{x}_j|}
{|b_i|+\sum_j |A_{ij}\hat{x}_j|}\le 10^{-8}.
$$

This bounds the componentwise backward error. Estimating the error in
the solution also requires information about the inverse operator.
The [heat example](EXAMPLES.md#from-an-integral-to-a-temperature) uses
a bound for its discrete Dirichlet operator to combine errors from the
load integrals and linear solve.

[Full solves](https://github.com/dots0101/xcal-riscv/commit/7b281a3) ·
[Refinement and verification](https://github.com/dots0101/xcal-riscv/commit/004760c)

## 13 December 2026

### Integrating the arithmetic unit into MyCPU T4

The five-stage T4 issues XACC commands in MEM. A 53×53 multiplier serves
both exact binary64 products and integer multiply-add operations. The
[ISA](../xcal/XACC_SPEC.md) keeps integer carry and accumulator state
separately accessible. Reusing that multiplier to add integer MAC to the
exact accumulator cost 435 additional ECP5 combinational cells and no
additional DSP blocks in the [complete CPU comparison](AREA.csv).

### Measuring a complete power-network solve

The [1138_bus experiment at f98339e](https://github.com/dots0101/xcal-riscv/blob/f98339e41d660ae66af673be11f86ac181967da2/docs/REPORT.md)
held the sparse solver and certification procedure fixed. The software
comparison changed the global dot-product kernel. The hybrid used
TwoProduct before xsum and a full-range fallback for exceptional products.
It was the fastest by retired instructions among four tested variants.
That variant was then timed on T4.

| Configuration | Simulated T4 cycles |
|---|---:|
| TwoProduct + xsum hybrid | 2,088,476,768 |
| Xcal software | 1,833,918,934 |
| Xcal with XACC | 520,254,884 |
| T4 with parallel Polkadot accumulator | 511,368,917 |

The four saved vectors matched byte for byte. Xcal software gained
1.139× over the hybrid. Enabling XACC gained another 3.525×, for 4.014×
overall. The parallel design took fewer cycles. XACC used 12,494 versus
85,453 combinational cells for the complete CPUs, a reduction of 85.38%
at a cost of 1.74% more cycles. The parallel design exceeded the selected
device's capacity. The two units also differ in flag and context handling.

The same study ran `thermal1`, `bcsstk18` and `G2_circuit` through
rv32emu with the AXI unit. The largest system had 150,102 unknowns.
All four systems met the backward-error threshold. The host independently
checked each row using rational arithmetic.

### Isolating software and hardware gains in calculus

A [two-by-two experiment](LAYERS.csv) paired two mathematical methods
with two processor configurations. A one-byte selector changed the method
on each processor. For example,

$$
\int_0^1 e^{-x^2}\,dx
=\frac{\sqrt{\pi}}{2}\bigl(\operatorname{erf}(1)-\operatorname{erf}(0)\bigr).
$$

At 1,024 bits, this identity cut the evaluation count from 131 to two.
The change saved a factor of 13.49 in cycles on standard T4. The same method gained
another 1.23× with XACC. A [separate comparison](ISA.csv) held the
production method fixed across standard T4, integer MAC and full XACC.
Carry rows extended the packed product path through 80 words, enough
for the guard words in the 2,048-bit tests.

Giving the [MPFR/GMP comparator](GENZ_T4.csv) its fastest valid result
across eight working precisions reduced the 512-bit advantage from
1.389× to 1.250×. On the [mixed quadrature set](MIXED.csv), providing
precomputed nodes and weights to FLINT reversed the first-call ranking.
The tables distinguish first use, precomputed rules and repeated calls.

### Checking boundaries and examples

The trigonometric reflection rule encloses the gap between a supplied
decimal endpoint and the exact reflection point.
[Forty-eight shifted intervals](../xcal/tools/test_reflection.py) exercise
both signs of that correction. Other regressions cover a derivative near
zero, convergence on the last allowed root iteration, conflicting CLI
options and cancellation of duplicate diagonal entries in Jacobi
preconditioning.

The [example tests](../xcal/tests/test_examples.py) execute 21 commands.
The [Borwein experiment](BORWEIN.md) uses Fourier inversion for long
products of sinc functions. An independent integer calculation checks
71 enclosures at 640 bits. The first departures from the initial values
occur at denominators 15 and 113. General quadrature timings exclude this
family-specific reduction.

## 14 December 2026

### Replaying the matrix accuracy cases

The [current library](https://github.com/dots0101/xcal-riscv/tree/01282de69a6bc13caeed5a27527e2d48a1833396/xcal)
ran the archived 168 matrix products on the host and in RV32IM software.
Both outputs matched the independently rounded references byte for byte.
The original AXI output was checked from the archive. The host FMA
control rounds after every multiply-add, which can change the final bit
without violating the usual floating-point error bound.

| Implementation | Entries differing from the one-rounding reference, out of 430,080 | Permutations changing any output, out of 120 |
|---|---:|---:|
| Host `xc_gemm` | 0 | 0 |
| RV32IM software `xc_gemm` | 0 | 0 |
| Sequential host FMA | 127,758 | 120 |

To reproduce the host comparison on a little-endian machine with a full
Git history, first follow the [host build](../README.md#build-and-run).
From the repository root, run the following in a POSIX shell.

```sh
rev=b4032e7d2b696028fc30cc491c06be194886ed3d
d=xcal/build/gemm-replay
mkdir -p "$d"
git show "$rev:xcal/tests/blas_accuracy_client.c" > "$d/client.c"
git show "$rev:xcal/results/review/blas_accuracy.zip" > "$d/records.zip"
python3 -m zipfile -e "$d/records.zip" "$d"
data="$d/build/review/blas"
cc -std=c11 -O3 -fno-fast-math -ffp-contract=off -Ixcal/include \
   "$d/client.c" xcal/build/host/libxcal.a -lm -o "$d/gemm"
"$d/gemm" "$data/inputs.bin" "$d/actual.bin"
cmp "$d/actual.bin" "$data/host.bin"
```

The [original driver](https://github.com/dots0101/xcal-riscv/blob/b4032e7d2b696028fc30cc491c06be194886ed3d/xcal/tools/test_blas_accuracy.py)
documents the input generator and target builds.
[Current sparse timings](SPARSE.csv) use two additional stiffness
matrices. With zero added memory waits, enabling XACC reduced simulated
cycles by factors of 3.19 on `bcsstk01` and 4.14 on `bcsstk04`.
With two added wait cycles the ratios were 3.72 and 4.61. Each pair
produced byte-identical solutions.

### Timing root solvers across 15 families

The cube-root example reaches a 10.49× algorithm speedup at 2,048 bits.
The [128-bit comparison](ROOTS.md) covers 154 brackets. Each one ran
with bisection and interval Newton on standard T4 and T4 with XACC.
Newton reduced cycles on 153 inputs. Its geometric mean gain on
standard T4 was 2.074×. The same method on XACC gained a further 1.014×.
The 72 rewritten inputs retain their own group in the results because
changing the expression can change its evaluation cost.

The [replay](ROOTS.md#replay-on-t4) uses the same short ELF names as
the original experiments. For the 128-bit cube root, passing an absolute
path instead of `S2.elf` added 33 cycles in one run. The simulator passes
this string to the program, and the counters include startup.
