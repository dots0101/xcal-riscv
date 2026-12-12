/* SPDX-License-Identifier: MIT */
#include "xcalculus.h"
#ifdef __riscv
#include "target_io.h"
#else
#include <stdio.h>
#endif
static double values[12];
static unsigned statuses[12];
static double odd_tail(double x, void *ctx) {
    (void)ctx;
    return x / (1 + x * x);
}
static double zero(double x, void *ctx) {
    (void)x;
    (void)ctx;
    return 0;
}
int main(void) {
    xc_interval w[256];
    xc_integral_result r;
    statuses[0] = xc_integrate_improper(odd_tail, 0, 0, -1, 0, 1, 1e-12, 1e-12, w, 256, 20000, &r);
    values[0] = r.value;
    statuses[1] = xc_principal_value_infinite(odd_tail, 0, 1e-13, 1e-13, w, 256, 20000, &r);
    values[1] = r.value;
    const double poles[2] = {0, 0}, coefficients[2] = {1, 1};
    unsigned orders[2] = {3, 1};
    statuses[2] = xc_principal_value_laurent(zero, 0, -1, 2, poles, coefficients, orders, 1, 1e-13,
                                             1e-13, w, 256, 20000, &r);
    values[2] = r.value;
    statuses[3] = xc_principal_value_laurent(zero, 0, -1, 2, poles, coefficients, orders, 2, 1e-13,
                                             1e-13, w, 256, 20000, &r);
    values[3] = r.value;
    orders[0] = 2;
    statuses[4] = xc_principal_value_laurent(zero, 0, -1, 1, poles, coefficients, orders, 1, 1e-13,
                                             1e-13, w, 256, 20000, &r);
    values[4] = r.value;
    const double input[7] = {1e-300, 1e-100, 1e-10, .01, .3, .5, 2};
    for (unsigned i = 0; i < 7; i++) {
        values[i + 5] = xc_li_integral(input[i], 0);
        statuses[i + 5] = !xc_finite(values[i + 5]);
    }
#ifdef __riscv
    target_write(values, sizeof(values));
    target_write(statuses, sizeof(statuses));
#else
    for (unsigned i = 0; i < 12; i++)
        printf("%u %.17g %u\n", i, values[i], statuses[i]);
#endif
    return 0;
}
