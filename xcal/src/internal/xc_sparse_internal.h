/* SPDX-License-Identifier: MIT */
#ifndef XC_SPARSE_INTERNAL_H
#define XC_SPARSE_INTERNAL_H
#include "xc_verify.h"

/* A, b and x have already passed the public validation. The solver keeps A
 * and b unchanged and checks every updated x before calling this function. */
void xc_verify_solution_validated(const xc_csr_matrix *a, const double *b, const double *x,
                                  xc_solution_certificate *out);
/* Test the same certificate, stopping at the first row above tolerance.
 * Success returns the complete certificate. Failure returns infinite bounds,
 * since the unvisited rows have no finite bound yet. */
int xc_verify_solution_bounded_validated(const xc_csr_matrix *a, const double *b, const double *x,
                                         double tolerance, xc_solution_certificate *out);
#endif
