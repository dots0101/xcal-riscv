/* SPDX-License-Identifier: MIT
 * Same gather, row order, data and output for every backend. Compute the
 * complete b-A*x residual, with one rounding after each exact row sum.
 */
#include "xc_acc.h"
#include "xc_fma.h"
#include "target_io.h"
#include "residual_data.h"
double xc_fma_dot(const double *, ptrdiff_t, const double *, ptrdiff_t, size_t);
static double left[MAX_ROW + 1], right[MAX_ROW + 1], residual[DIMENSION];
int main(void) {
    for (size_t i = 0; i < DIMENSION; ++i) {
        size_t n = row[i + 1] - row[i];
        left[0] = rhs[i];
        right[0] = 1;
        for (size_t j = 0; j < n; ++j) {
            size_t k = row[i] + j;
            left[j + 1] = -value[k];
            right[j + 1] = solution[column[k]];
        }
#if XCAL_RESIDUAL_BACKEND == 1
        residual[i] = xc_dot64(left, 1, right, 1, n + 1, 0);
#elif XCAL_RESIDUAL_BACKEND == 0
        residual[i] = xc_dot64_sw(left, 1, right, 1, n + 1, 0);
#else
        residual[i] = xc_fma_dot(left, 1, right, 1, n + 1);
#endif
    }
    target_write(residual, sizeof(residual));
    return 0;
}
