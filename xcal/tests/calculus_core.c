/* SPDX-License-Identifier: MIT
 * Fixed argv for the clocked CPU, whose minimal runtime has no argv loader. */
#include "calculus_command.h"
#include <stdio.h>
#ifndef XC_CORE_CASE
#define XC_CORE_CASE 0
#endif
int main(void) {
    char *arguments[][8] = {
        {"xcal", "root", "x^3-2", "1", "2", "1024", "--both"},
        {"xcal", "integrate", "exp(-x*x)", "0", "1", "512", "--both"},
        {"xcal", "pv", "exp(x)", "-1", "1", "0", "256", "--both"},
        {"xcal", "integrate", "1/(1+x*x)", "0", "inf", "256", "--both"},
    };
    _Static_assert(XC_CORE_CASE >= 0 && XC_CORE_CASE < 4, "known CPU workload");
    int status = xc_calculus_command(XC_CORE_CASE == 2 ? 8 : 7, arguments[XC_CORE_CASE]);
    fflush(stdout);
    return status;
}
