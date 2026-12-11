/* SPDX-License-Identifier: MIT */
#include "xc_verify.h"
#include "target_io.h"
#include "certificate_data.h"

int main(void) {
    xc_csr_matrix a = {DIMENSION, sizeof(column) / sizeof(*column), row, column, value};
    xc_solution_certificate certificate;
    uint32_t status = xc_verify_solution(&a, rhs, solution, &certificate);
    uint32_t n = DIMENSION, worst = (uint32_t)certificate.worst_row;
    target_write(&n, sizeof(n));
    target_write(&status, sizeof(status));
    target_write(&certificate.residual_inf_upper, sizeof(double));
    target_write(&certificate.componentwise_backward_error_upper, sizeof(double));
    target_write(&worst, sizeof(worst));
    return status != XC_OK;
}
