/* SPDX-License-Identifier: MIT */
#include "xcalculus.h"
#ifdef XCAL_TARGET
#include "target_io.h"
#else
#include <stdio.h>
#endif
double numeric_results[20];
uint32_t numeric_status[20];
static xc_interval quadrature_workspace[2048];
static double gaussian(double x, void *ctx) {
    (void)ctx;
    return xc_exp(-x * x);
}
static double fresnel(double x, void *ctx) {
    (void)ctx;
    return xc_sin(x * x);
}
static double sinc_fn(double x, void *ctx) {
    (void)ctx;
    return x == 0 ? 1 : xc_sin(x) / x;
}
static double root_fn(double x, void *ctx) {
    (void)ctx;
    return x * x * x - 2;
}
static double root_df(double x, void *ctx) {
    (void)ctx;
    return 3 * x * x;
}
static double square_root_derivative(double x, void *ctx) {
    (void)ctx;
    return 1 / (2 * xc_sqrt(x));
}
static double twice_x(double x, void *ctx) {
    (void)ctx;
    return 2 * x;
}
static double log_fn(double x, void *ctx) {
    (void)ctx;
    return xc_log(x);
}
static double inverse_sqrt(double x, void *ctx) {
    (void)ctx;
    return 1 / xc_sqrt(x);
}
static double exp_tail(double x, void *ctx) {
    (void)ctx;
    return xc_exp(-x);
}
static double cauchy_density(double x, void *ctx) {
    (void)ctx;
    return 1 / (1 + x * x);
}
static double one_fn(double x, void *ctx) {
    (void)x;
    (void)ctx;
    return 1;
}
static double zero_fn(double x, void *ctx) {
    (void)x;
    (void)ctx;
    return 0;
}
static double exp_fn(double x, void *ctx) {
    (void)ctx;
    return xc_exp(x);
}
int main(void) {
    xc_function f[8] = {gaussian, fresnel, sinc_fn,      square_root_derivative,
                        twice_x,  log_fn,  inverse_sqrt, gaussian};
    double a[8] = {0, 0, 0, 36, 0, 0, 0, 3}, b[8] = {1, 3, 10, 144, 3, 1, 1, -3};
    for (unsigned i = 0; i < 8; ++i) {
        xc_integral_result q;
        numeric_status[i] =
            xc_integrate(f[i], 0, a[i], b[i], 2e-13, 3e-13, quadrature_workspace, 2048, 200000, &q);
        numeric_results[i] = q.value;
    }
    xc_root_result r;
    numeric_status[8] = xc_root(root_fn, root_df, 0, 0, 2, 0, 200, &r);
    numeric_results[8] = r.value;
    numeric_status[9] = xc_root(xc_li_integral, xc_li_derivative, 0, 1.1, 2, 0, 200, &r);
    numeric_results[9] = r.value;
    numeric_results[10] = xc_li_integral(numeric_results[9], 0);
    numeric_results[11] = (numeric_results[3] + numeric_results[4]) / 3;
    /* d/dx [exp(sin(x))*log(1+x^2)+atan(x)] at 0.3. */
    xc_dual x = xd_var(.3);
    xc_dual y = xd_add(xd_mul(xd_exp(xd_sin(x)), xd_log1p(xd_mul(x, x))), xd_atan(x));
    numeric_results[12] = y.v;
    numeric_results[13] = y.d;
    xc_integral_result q;
    numeric_status[14] = xc_integrate_improper(exp_tail, 0, 0, 0, 0, 1, 2e-13, 3e-13,
                                               quadrature_workspace, 2048, 200000, &q);
    numeric_results[14] = q.value;
    numeric_status[15] = xc_integrate_improper(gaussian, 0, 0, -1, 0, 1, 2e-13, 3e-13,
                                               quadrature_workspace, 2048, 200000, &q);
    numeric_results[15] = q.value;
    numeric_status[16] = xc_principal_value(one_fn, zero_fn, 0, -1, 2, 0, 2e-13, 3e-13,
                                            quadrature_workspace, 2048, 200000, &q);
    numeric_results[16] = q.value;
    double poles[2] = {-1, 1}, residues[2] = {-.5, .5};
    numeric_status[17] = xc_principal_value_parts(zero_fn, 0, -2, 2, poles, residues, 2, 2e-13,
                                                  3e-13, quadrature_workspace, 2048, 200000, &q);
    numeric_results[17] = q.value;
    numeric_status[18] = xc_integrate_improper(cauchy_density, 0, 0, -1, 0, 1, 2e-13, 3e-13,
                                               quadrature_workspace, 2048, 200000, &q);
    numeric_results[18] = q.value;
    numeric_status[19] = xc_principal_value(exp_fn, exp_fn, 0, -1, 1, 0, 2e-13, 3e-13,
                                            quadrature_workspace, 2048, 200000, &q);
    numeric_results[19] = q.value;
    int failed = 0;
    for (unsigned i = 0; i < 20; ++i)
        if (numeric_status[i])
            failed = 1;
#ifdef XCAL_TARGET
    target_write(numeric_results, sizeof(numeric_results));
    target_write(numeric_status, sizeof(numeric_status));
#else
    printf("{\"values\":[");
    for (unsigned i = 0; i < 20; ++i)
        printf("%s%.17g", i ? "," : "", numeric_results[i]);
    printf("],\"status\":[");
    for (unsigned i = 0; i < 20; ++i)
        printf("%s%u", i ? "," : "", numeric_status[i]);
    puts("]}");
#endif
    return failed;
}
