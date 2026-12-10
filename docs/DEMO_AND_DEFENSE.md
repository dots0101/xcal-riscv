# Xcal: presentation and live defense outline

This outline uses the actual implementation and retained results. It supports
the [December 10 course requirements](https://hackmd.io/@sysprog/arch2026-projects):
an illustrated, personally narrated video of at least 25 minutes and a separate
recording of a full AI-agent defense of at least 20 minutes. It is neither a
recording nor a fabricated transcript. Group members must appear and identify
their contributions. Use your own recorded voice.

## A 27-minute illustrated presentation

| Time | Explain and show | Evidence to open |
|---|---|---|
| 0:00–3:00 | The real computation: a variable-conductivity heat equation becomes a sparse linear system. State the exact-dot question and the measured 127-point result. | [Numerical report](REFINEMENT_REPORT.md), [heat receipt](../xcal/results/refine/heat_scaling.json) |
| 3:00–6:00 | Show a cancellation example. Distinguish exact products and accumulation from repeatedly rounded FMA, and distinguish exact accumulation from an exact final PDE solution. | [Beginner guide](REFINEMENT_ZH_TW.md), [oracle](../xcal/tests/test_acc.py) |
| 6:00–10:00 | Draw the operand-to-product-to-accumulator-to-rounding path. Explain 4,288 bits, four partial products, the rounding modes, exceptional inputs and saved context. | [XACC RTL](../xcal/rtl/xc_acc_unit.sv), [software reference](../xcal/src/xc_acc.c) |
| 10:00–13:00 | Trace one custom instruction through decode, wait and writeback. Explain why application cycles include loads, setup, rounding and stores. | [CPU RTL](../xcal/rtl/rv32_xcal_core.sv), [target applications](../xcal/examples/refine_bench.c) |
| 13:00–16:00 | Explain the reusable numerical API: matrix products, derivatives, finite/infinite integrals and finite-interval principal values. Demonstrate the difference between a divergent ordinary integral and a defined principal value. | [Numerical contracts](REFINEMENT_REPORT.md), [Chinese examples](REFINEMENT_ZH_TW.md) |
| 16:00–19:00 | Show independent expected results and failure controls. Run the receipt checkers, explain what they verify, then show raw oracle/RTL/application evidence. | [Reproduction](REFINEMENT_REPRODUCE.md), [results](REFINEMENT_RESULTS.md) |
| 19:00–22:00 | Show AXI handshakes, generated Chisel RTL testing and an MMIO application. Separate course-interface compatibility from executing a completed course CPU. | [Integration](../xcal/integrations/mycpu/README.md), [hardware evidence](HARDWARE_INTEGRATION.md) |
| 22:00–25:00 | Compare all backends and costs, including ordinary FMA and Polkadot wins. Explain internal Fmax, memory timing, LUT/DSP/FF/RAM and why different numerical contracts matter. | [Hardware table](HARDWARE_INTEGRATION.md), raw archives linked there |
| 25:00–27:00 | Credit established algorithms and prior exact-accumulator work. State precisely which measured claim the evidence supports, which comparison it does not establish, and each member's actual contribution. | [Requirements comparison](REFINEMENT_REQUIREMENTS.md), source manifests and licenses |

The timestamps are a speaking guide, not evidence that a recording lasts that
long. Explain the diagrams and code in your own words instead of filling time
by reading every test count. For a long synthesis run, show its command and
retained result; do not substitute a prerecorded result for a claimed live run.

## Live defense prompts (at least 20 minutes in the actual recording)

The questioning agent should ask one question at a time, wait for the answer,
and adapt follow-up questions to the answer. A real defense can return to code
or measurements when an explanation is incomplete. Suggested starting points:

1. What application requires the numerical guarantee, and what does the heat
   experiment demonstrate about correctness and discretization error?
2. Derive the smallest possible binary64 product and explain why the accumulator
   needs thousands of bits. What bounds the permitted number of terms?
3. Why can FMA lose a small contribution even though multiplication and addition
   are fused? Show a retained failing input and explain its expected answer.
4. Walk through one multiply-accumulate operation in the RTL. Which work is
   serial, and how does that affect DSP usage and CPU waiting?
5. What is rounded, when, and under which mode? Explain overflow, subnormal
   output, signed zero and signaling NaN behavior using a concrete test.
6. What does the guarded TwoProduct+xsum baseline guarantee, and where is its
   numerical/status contract different? Why is a plain FMA comparison alone
   insufficient to support an exact-dot performance claim?
7. Why must the two tails of an improper ordinary integral converge separately?
   How does the principal-value API represent its singular part?
8. What happens if AXI write data arrives before its address, or a response is
   stalled? Identify the state that preserves the transaction.
9. Which actual CPU executed the MMIO application? What does the generated
   Chisel test prove about compatibility with the public course bundle?
10. Why do fewer cycles not automatically mean less elapsed time? Explain the
    25 MHz routing result and the external-memory timing boundary.
11. Where does Polkadot outperform this implementation? Which observed flag
    differences matter, and why must area/frequency be measured as well?
12. Which ideas predate this work? What would be required to strengthen the
    measured implementation claim into a defensible SOTA ranking?

For each substantive answer, point to a source location, a specification or an
experiment. Do not claim a recording, board run, instructor approval or personal
understanding solely because this outline exists.
