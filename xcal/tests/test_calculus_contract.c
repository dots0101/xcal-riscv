/* SPDX-License-Identifier: MIT */
#include "xc_vector.h"
#include <stdio.h>

static double cancelling_tail(double x, void *unused) {
    (void)unused;
    return x < 0 ? -xc_exp(x) : (1 + 1e-12) * xc_exp(-x);
}

static double cancelling_regular(double x, void *unused) {
    (void)x;
    (void)unused;
    return -xc_log(3) / 2 + 1e-14;
}

static int check_result(const char *name, enum xc_status status, const xc_integral_result *result,
                        double atol, double rtol) {
    double tolerance = rtol * xc_fabs(result->value);
    if (tolerance < atol)
        tolerance = atol;
    int valid = status != XC_OK || (xc_finite(result->value) && xc_finite(result->error) &&
                                    result->error >= 0 && result->error <= tolerance);
    printf("%s: status=%d value=%.17g estimate=%.17g tolerance=%.17g %s\n", name, status,
           result->value, result->error, tolerance, valid ? "PASS" : "FAIL");
    return valid;
}

int main(void) {
    xc_interval work[256];
    xc_integral_result result;
    const double pole = .5, residue = 1;
    const unsigned order = 1;
    int passed = 1;
    enum xc_status status = xc_integrate_improper(cancelling_tail, NULL, 0, -1, 0, 1, 0, 1e-10,
                                                  work, 256, 100000, &result);
    passed &= check_result("opposite tails", status, &result, 0, 1e-10);
    status = xc_principal_value_parts(cancelling_regular, NULL, 0, 2, &pole, &residue, 1, 0, 1e-10,
                                      work, 256, 100000, &result);
    passed &= check_result("PV cancellation", status, &result, 0, 1e-10);
    status = xc_principal_value_laurent(cancelling_regular, NULL, 0, 2, &pole, &residue, &order, 1,
                                        0, 1e-10, work, 256, 100000, &result);
    passed &= check_result("Laurent cancellation", status, &result, 0, 1e-10);
    return passed ? 0 : 1;
}
