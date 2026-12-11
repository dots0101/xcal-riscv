/* SPDX-License-Identifier: MIT */
#include "xc_sparse.h"
#include "target_io.h"
#include "sparse_data.h"
static double solution[SPARSE_N], work[6 * SPARSE_N + SPARSE_NNZ];
int main(void) {
    xc_csr_matrix a = {SPARSE_N, SPARSE_NNZ, sparse_row, sparse_col, sparse_val};
    xc_solver_result r;
    enum xc_status st = xc_sparse_pcg(&a, sparse_rhs, solution, XC_IC0, 0, 1e-8, 20000, work,
                                      sizeof(work) / sizeof(*work), &r);
    uint32_t header[4] = {SPARSE_N, (uint32_t)st, (uint32_t)r.iterations, 0};
    target_write(header, sizeof(header));
    target_write(&r.residual, sizeof(r.residual));
    target_write(solution, sizeof(solution));
    return (int)st;
}
