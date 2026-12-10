/* SPDX-License-Identifier: MIT
 * A standalone installed-library client. Small closed-form examples make each
 * interface inspectable; large engineering performance is measured separately.
 */
#include <xc_vector.h>
#include <stdio.h>

static double decay(double x, void *context) {
    (void)context;
    return xc_exp(-x);
}

static double endpoint(double x, double distance_left, double distance_right,
                       void *context) {
    (void)x;
    (void)context;
    /* Distances stay usable even when x rounds to an endpoint. */
    return 1 / xc_sqrt(distance_left) / xc_sqrt(distance_right);
}

static double zero(double x, void *context) {
    (void)x;
    (void)context;
    return 0;
}

static enum xc_status field(const xc_dual *x, size_t n, xc_dual *y, size_t m,
                            void *context) {
    (void)context;
    if (n != 3 || m != 3)
        return XC_BAD_ARGUMENT;
    /* F(x,y,z) = (xy, yz, zx); dual operations carry derivatives. */
    y[0] = xd_mul(x[0], x[1]);
    y[1] = xd_mul(x[1], x[2]);
    y[2] = xd_mul(x[2], x[0]);
    return XC_OK;
}

int main(void) {
    xc_interval intervals[64];
    xc_integral_result tail, singular, pv;
    if (xc_integrate_improper(decay, NULL, 0, 0, 0, 1, 1e-10, 1e-10,
                              intervals, 64, 10000, &tail) != XC_OK)
        return 1;
    if (xc_integrate_tanh_sinh(endpoint, NULL, 0, 1, 1e-10, 1e-10, 10,
                               50000, &singular) != XC_OK)
        return 2;
    const double pole = 0.5, residue = 1;
    if (xc_principal_value_parts(zero, NULL, 0, 2, &pole, &residue, 1,
                                 1e-10, 1e-10, intervals, 64, 10000, &pv) != XC_OK)
        return 3;
    /* These are closed-form checks, not claims that quadrature's error
     * estimates are rigorous enclosures for arbitrary callbacks. */
    if (xc_fabs(tail.value - 1) > 1e-9 ||
        xc_fabs(singular.value - 3.14159265358979323846) > 1e-9 ||
        xc_fabs(pv.value - xc_log(3)) > 1e-9)
        return 4;

    const double point[] = {1, 2, 3};
    const double expected_jacobian[] = {2, 1, 0, 0, 3, 2, 3, 0, 1};
    double value[3], jacobian[9], curl[3];
    xc_dual work[6];
    if (xc_jacobian(field, NULL, point, 3, 3, value, jacobian, work, 6) != XC_OK)
        return 5;
    for (size_t i = 0; i < 9; ++i)
        if (jacobian[i] != expected_jacobian[i])
            return 6;
    xc_curl3(jacobian, curl);
    if (xc_divergence(jacobian, 3) != 6 || curl[0] != -2 || curl[1] != -3 || curl[2] != -1)
        return 7;

    const double matrix[] = {2, -1, -1, 2}, expected_product[] = {5, -4, -4, 5};
    double product[4];
    if (xc_gemm(2, 2, 2, matrix, 2, matrix, 2, product, 2) != XC_OK)
        return 8;
    for (size_t i = 0; i < 4; ++i)
        if (product[i] != expected_product[i])
            return 9;
    printf("infinite integral = %.12g; endpoint integral = %.12g; Cauchy PV = %.12g\n",
           tail.value, singular.value, pv.value);
    printf("Jacobian checked; divergence = 6; curl = [-2, -3, -1]; matrix product checked\n");
    return 0;
}
