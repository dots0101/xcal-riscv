# Presentation and defense

The [course requirements](https://hackmd.io/@sysprog/arch2026-projects) specify
an illustrated presentation of at least 25 minutes using the students' own
recorded voices, with every member appearing and explaining their contribution.
A separate full AI defense recording must last at least 20 minutes. Use the
[report](REPORT.md), [guide](CURRENT_GUIDE_ZH_TW.md) and actual evidence when
preparing the demonstrations.

## A 28-minute presentation

| Time | Explanation and demonstration |
|---|---|
| 0–3 | Show the complete T4 solve and resource/cycle comparison. State the numerical contract and intended user. |
| 3–6 | Run a Gaussian integral and bracketed root. Explain lower/upper bounds and absolute/relative accuracy. |
| 6–9 | Run a logarithmic endpoint, an infinite oscillatory integral and a principal value. Explain their convergence conditions. |
| 9–12 | Trace heat-source integration into the load vector, shared sparse solver and discrete error bound. |
| 12–16 | Derive exact binary64 accumulation and 32-bit-limb multiplication through the shared 53×53 multiplier. |
| 16–20 | Trace an R4 operation through T4 forwarding and MEM completion. Demonstrate context preservation and illegal-instruction tests. |
| 20–24 | Open the complete public table, including analytic FLINT and exact-software competitors. Explain software gains versus additional hardware gains. |
| 24–26 | Check the three FPGA seeds, public placement-capacity result, a complete vector and an exact row certificate. |
| 26–28 | Explain prior art, the measured contribution, reproduction and each member's implementation work. |

Long simulations can be demonstrated using their command, executable hash,
complete saved output and independent checker. Label live and recorded runs.

## Three live comparisons

Start with the [current report](REPORT.md). Keep a terminal in xcal/ and
open the three CSV files in a text editor. Use the same precision and
accuracy option on each side.

1. Show `integrate 'exp(-x*x)' 0 1 1024 --both`. In [LAYERS](LAYERS.csv)
   identify the four cells, explain the 131-to-two evaluation change, and
   calculate the two ratios. In [ISA](ISA.csv), show the 128-bit counterexample.
2. Show `integrate 'exp(sin(x)+x*x/3)' 0 1 128 --relative`. Explain why
   the callback needs panels. In [MIXED](MIXED.csv), compare cold, repeated
   and pretabulated FLINT. Explain why the ratios change sign around one.
3. In [GENZ_T4](GENZ_T4.csv), pick a win and a loss. Derive the reciprocal
   formula in family 3. Explain the 54-to-48 reduction and the difference
   between image size, heap increment and the 1 MiB model limit.

For a challenge to formula recognition, run the
[shifted-endpoint test](../xcal/tools/test_reflection.py). Derive the
signed correction from the interval length and range. Explain why the
512-bit FLINT-31 result can improve over the previous submission by
1,053× and still lose to the compiled analytic control by about 11×.

For the separate AI defense, use four five-minute discussions and leave
time for follow-up questions. Start from an unseen expression, a sign or
domain error, a carry trace across words 65 and 66, and a challenge to
the baseline choice. Demonstrate how an incorrect answer would be detected.
The student must record the actual interaction.

## Questions to practice

1. Derive the full-width contract for `--both`. Why is relative accuracy hard near zero?
2. Why does increasing arithmetic precision fail when input uncertainty is already too large?
3. What proves a quadrature remainder or omitted infinite tail? Which domain assumptions are checked?
4. Derive the difference between an ordinary improper integral and a principal value.
5. How do the primitive and endpoint rules handle classes of expressions without recognizing benchmark IDs?
6. Derive the 4288-bit state requirement and the 2^-2148 product alignment.
7. Show how 53-bit packed integer chunks reconstruct every product bit. Explain square symmetry and the carry interface.
8. Why do native and AXI product thresholds differ? When is ordinary software multiplication cheaper?
9. Why is XACC issued in MEM? Trace a load-use dependency, a canceled younger instruction and a pending interrupt.
10. What changes in T4 when XACC is disabled? What does the third register operand cost?
11. Why does a narrow reused accumulator save area, and exactly which extra cycles does it require?
12. What does the public design's failed placement establish? Why is it insufficient to claim a routed frequency or power advantage?
13. Why can compiled analytic FLINT beat a general expression engine using the same mathematical identity?
14. Why is ordinary xsum alone not an exact dot product? Derive the conditions for an error-free TwoProduct.
15. How did the software-FMA failure invalidate cancellation guarantees, and how is the corrected target implementation checked?
16. Which full matrix steps execute on RISC-V? What does the host do before and after execution?
17. Derive the componentwise backward error and the heat example's discrete forward-error bound. Which PDE error remains a modeling/discretization question?
18. Which evidence binds a result to source, executable and simulator? Why does a hash by itself not prove a numerical theorem?

For each answer, predict the effect of a small input or design change before
opening the measured result. Use code and arithmetic to explain the prediction.
