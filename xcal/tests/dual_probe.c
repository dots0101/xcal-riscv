/* SPDX-License-Identifier: MIT */
#include "xcalculus.h"
xc_dual dual_probe(unsigned op, double x) {
    xc_dual a = xd_var(x);
    switch (op) {
    case 0:
        return xd_exp(a);
    case 1:
        return xd_log(a);
    case 2:
        return xd_sin(a);
    case 3:
        return xd_cos(a);
    case 4:
        return xd_tan(a);
    case 5:
        return xd_asin(a);
    case 6:
        return xd_acos(a);
    case 7:
        return xd_atan(a);
    case 8:
        return xd_sinh(a);
    case 9:
        return xd_cosh(a);
    case 10:
        return xd_tanh(a);
    case 11:
        return xd_asinh(a);
    case 12:
        return xd_acosh(a);
    case 13:
        return xd_atanh(a);
    case 14:
        return xd_sqrt(a);
    case 15:
        return xd_cbrt(a);
    case 16:
        return xd_log1p(a);
    case 17:
        return xd_expm1(a);
    case 18:
        return xd_sec(a);
    case 19:
        return xd_csc(a);
    case 20:
        return xd_cot(a);
    case 21:
        return xd_asec(a);
    case 22:
        return xd_acsc(a);
    case 23:
        return xd_acot(a);
    case 24:
        return xd_sech(a);
    case 25:
        return xd_csch(a);
    case 26:
        return xd_coth(a);
    case 27:
        return xd_asech(a);
    case 28:
        return xd_acsch(a);
    case 29:
        return xd_acoth(a);
    case 30:
        return xd_sqrt(xd_mul(a, a));
    case 31:
        return xd_pow(a, xd_const(3));
    case 32:
        return xd_rootn(a, 3);
    case 33:
        return xd_pow(xd_const(-2), xd_add(xd_mul(a, a), xd_const(3)));
    default:
        return xd_add(xd_mul(xd_exp(xd_sin(a)), xd_log1p(xd_mul(a, a))), xd_atan(a));
    }
}
