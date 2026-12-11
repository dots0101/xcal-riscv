# Xcal presentation and defense preparation

Use the current [English report](REPORT.md) and [Chinese explanation](CURRENT_GUIDE_ZH_TW.md).
The course requires a personally voiced illustrated presentation of at least
25 minutes and a separate AI-agent defense recording of at least 20 minutes.
Every group member must appear and explain their actual contribution. This
outline is preparation material, not a recording or a fabricated transcript.

## A 28-minute presentation

| Time | Explain and demonstrate |
|---|---|
| 0–3 min | State the problem: a native RISC-V program needs a numerical answer with a checkable error bound. Run a Gaussian integral and the cube-root example. |
| 3–6 min | Explain [L,U], absolute versus relative width, and why an interval crossing zero cannot establish relative accuracy for a tiny nonzero answer. Run `x-0.1+1e-100` at x=0.1. |
| 6–9 min | Run endpoint and infinite integrals. Contrast the ordinary integral of x/(1+x²) over the real line with its symmetric principal value. |
| 9–12 min | Run the heat pipeline. Trace enclosed source integrals into CSR loads, the shared PCG core, and the combined forward-error certificate. Locate both paths to the same XACC backend. |
| 12–16 min | Explain how a Gauss panel gets a remainder bound, how the global error budget is checked, and why more samples alone do not prove an infinite tail. Show the exact-integer table certificate. |
| 16–20 min | Derive the 53-bit decomposition of a multiprecision integer. Explain why the XACC output retains every product bit, the 2,016-bit input limit, and the software fallback. Trace one CUSTOM-1 or AXI operation. |
| 20–24 min | Open all FLINT rows, including warm defeats. Explain code/data size, heap high-water measurement, cold versus repeated calls, and why CPU cycles are a separate experiment. |
| 24–26 min | Run the source/evidence checker. Show one full integer-product output, one clocked-CPU log and the matching software/hardware output. |
| 26–28 min | Attribute established algorithms and upstream software. Explain the actual implementation contribution, intended users, supported contracts and each member's contribution. |

For long simulations, identify the command and its saved receipt. Distinguish
showing a recorded result from executing a live run. Do not read every digit
or test count to fill time; explain what the evidence establishes.

## Defense questions

The interviewer should ask one question at a time, listen to the answer, and
follow the answer into code or experiments. Useful questions include:

1. What does a successful `--both` result guarantee? Why is the full interval width used?
2. Why can an absolute-accuracy result still have no useful relative digits near zero?
3. How are decimal inputs and decimal outputs rounded? Which side of the enclosure would an incorrect rounding direction break?
4. Derive the difference between an ordinary improper integral and a Cauchy principal value using x/(1+x²).
5. Which assumption permits the Gauss remainder bound? What happens if the proposed complex disk crosses a pole or branch cut?
6. How does the code prove an omitted tail is small? Why does sampling a few distant points fail as a proof?
7. Explain the regression caused by assigning the same panel budget forever, and the different problem caused by allocating solely by interval length.
8. Derive the exact integer-product reconstruction from 53-bit pieces and the 2⁻¹⁰²² scaling. Where does the output start in the accumulator?
9. Why does hardware dispatch use a size threshold? Show a workload where the additional adapter cost matters.
10. Why does FLINT win the warm comparison? How would you challenge Xcal's cold-start claim fairly?
11. What is included in the executable-size and heap measurements? Which memory costs are not measured by the program-break high-water counter?
12. Which exact CPU and peripheral executed each experiment? How would changing memory wait states affect the interpretation?
13. How do the frozen executables, source hashes, complete outputs and independent references connect? What does a hash alone fail to prove?
14. What distinguishes a root enclosure from a uniqueness proof or an all-roots algorithm?
15. Which parts are established mathematics or upstream code, and which implementation decisions did this project change?
16. Why could a valid solution previously exhaust 508 iterations? Derive the difference between the normwise residual and componentwise backward-error stopping conditions.
17. Derive the heat pipeline's combined error bound. Which errors come from quadrature, conversion and the linear solve, and which belong to mesh/model approximation?

Practice by changing an input or predicting a small code change, then checking
the prediction. A useful defense demonstrates understanding of behavior and
evidence, rather than memorization of this question list.
