/* SPDX-License-Identifier: MIT */
#ifndef XC_VERIFY_ADAPTIVE_H
#define XC_VERIFY_ADAPTIVE_H
#include "xc_verify.h"

/* A cheaper certificate for CPUs with an ordinary fused multiply-add.
 * The matrix/input/rounding requirements are those of xc_verify_solution.
 * Two FMA sums and a conservative forward-error bound are attempted first.
 * An inconclusive coarse bound is tightened using the same error allowance,
 * without recomputing either sum or allocating additional storage.
 * If they cannot prove the requested positive finite threshold, the function
 * falls back to xc_verify_solution and sets *used_exact to 1 (otherwise 0).
 * Both paths return conservative bounds, but the FMA path can be looser.
 * XC_OK means a bound was computed: callers MUST still compare the returned
 * componentwise_backward_error_upper with threshold. No forward-error claim.
 * Requires an IEEE binary64 FMA with gradual underflow, round-to-nearest,
 * and no fast-math. RV32IMFD uses fmadd.d; RV32IM uses target software FMA.
 * Neither target path calls host arithmetic.
 * Inputs, out and used_exact must not overlap. No allocation is performed.
 */
enum xc_status xc_verify_solution_adaptive(const xc_csr_matrix *a, const double *b,
                                           const double *x, double threshold,
                                           xc_solution_certificate *out,
                                           unsigned *used_exact);
#endif
