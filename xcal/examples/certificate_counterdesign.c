/* SPDX-License-Identifier: MIT */
#include "xc_verify.h"
#include "target_io.h"
#include "certificate_data.h"
enum xc_status XCAL_VERIFY_FUNCTION(const xc_csr_matrix *, const double *, const double *, double,
                                    xc_solution_certificate *, unsigned *);
int main(void) {
    xc_csr_matrix a = {DIMENSION, sizeof(column) / sizeof(*column), row, column, value};
    xc_solution_certificate certificate;
    unsigned fallback;
    uint32_t status = XCAL_VERIFY_FUNCTION(&a, rhs, solution, 1e-8, &certificate, &fallback),
             n = DIMENSION, worst = (uint32_t)certificate.worst_row;
    target_write(&n, 4);
    target_write(&status, 4);
    target_write(&certificate.residual_inf_upper, 8);
    target_write(&certificate.componentwise_backward_error_upper, 8);
    target_write(&worst, 4);
    target_write(&fallback, 4);
    return status != XC_OK;
}
