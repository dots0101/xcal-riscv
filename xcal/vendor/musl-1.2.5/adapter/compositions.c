/* SPDX-License-Identifier: MIT
 * Xcal compositions of the included binary64 elementary functions.
 * These definitions add explicit real branches for integer roots and the
 * reciprocal trigonometric / hyperbolic families. */
#include <stdint.h>
#include <float.h>
#include <math.h>
#include "xc_math.h"

double xc_fma(double x, double y, double z)
{
    /* With a zero addend and nonzero operands, the product is the only
     * rounding. Preserve its sign when a tiny negative product rounds to
     * -0; adding +0 afterward would incorrectly change it to +0. Keep the
     * upstream path for actual zero products, whose two zero signs matter. */
    if (z == 0.0 && x != 0.0 && y != 0.0) return x*y;
    return xc_private_fma(x, y, z);
}

double xc_rootn(double x, int32_t n)
{
    if (n == 0) return NAN;
    if (n == 1) return x;
    if (n == 2) return xc_sqrt(x);
    if (n == 3) return xc_cbrt(x);
    if (x < 0.0 && ((uint32_t)n & 1u) == 0) return NAN;
    if (x == 0.0 && ((uint32_t)n & 1u))
        return n > 0 ? x : xc_copysign(INFINITY, x);
    if (!isfinite(x) || x == 0.0)
        return xc_copysign(xc_pow(xc_fabs(x), 1.0 / (double)n),
                          ((uint32_t)n & 1u) ? x : 1.0);
    /* Reduce the binary exponent before taking a fractional power. A direct
     * pow(x, 1/n) amplifies the rounding error of 1/n by log(x), especially
     * for very large/small x. Here only the reduced exponent is divided. */
    int e;
    double m = xc_frexp(xc_fabs(x), &e);
    int64_t q = (int64_t)e / (int64_t)n;
    int64_t r = (int64_t)e - q * (int64_t)n;
    double z = xc_exp2(((double)r + xc_log2(m)) / (double)n);
    z = xc_scalbn(z, (int)q);
    return xc_copysign(z, x);
}

double xc_powi(double x, int32_t n)
{
    /* The binary64 pow implementation handles every 32-bit integer exactly
     * as an exponent, including INT32_MIN, zero, infinities and signed zero. */
    return xc_pow(x, (double)n);
}

double xc_logbase(double x, double base)
{
    if (!(base > 0.0) || base == 1.0 || !isfinite(base)) return NAN;
    return xc_log(x) / xc_log(base);
}

double xc_sec(double x) { return 1.0 / xc_cos(x); }
double xc_csc(double x) { return 1.0 / xc_sin(x); }
double xc_cot(double x) { return 1.0 / xc_tan(x); }
double xc_asec(double x)
{
    double a = xc_fabs(x);
    if (a < 1.0) return NAN;
    if (a <= 2.0) {
        double y = xc_sqrt((a - 1.0) * (a + 1.0));
        return xc_atan2(y, xc_copysign(1.0, x));
    }
    return xc_acos(1.0 / x);
}

double xc_acsc(double x)
{
    double a = xc_fabs(x);
    if (a < 1.0) return NAN;
    if (a <= 2.0) {
        double y = xc_sqrt((a - 1.0) * (a + 1.0));
        return xc_copysign(xc_atan2(1.0, y), x);
    }
    return xc_asin(1.0 / x);
}
/* Principal arccotangent in (0, pi), continuously extended to infinities. */
double xc_acot(double x) { return xc_atan2(1.0, x); }

double xc_sech(double x)
{
    double z = xc_exp(-xc_fabs(x));
    return 2.0 * z / (1.0 + z*z);
}

double xc_csch(double x)
{
    double a = xc_fabs(x);
    if (a < 1.0) return 1.0 / xc_sinh(x);
    double z = xc_exp(-a);
    return xc_copysign(2.0*z / (1.0-z*z), x);
}

double xc_coth(double x) { return 1.0 / xc_tanh(x); }

double xc_asech(double x)
{
    if (x < 0.0 || x > 1.0) return NAN;
    if (x < 0x1p-500) return 0x1.62e42fefa39efp-1 - xc_log(x);
    double y = xc_sqrt((1.0-x)*(1.0+x));
    if (x >= 0.5) return xc_log1p(((1.0-x)+y)/x);
    return xc_log1p(y)-xc_log(x);
}

double xc_acsch(double x)
{
    double a = xc_fabs(x);
    if (a < 0x1p-500)
        return xc_copysign(0x1.62e42fefa39efp-1 - xc_log(a), x);
    return xc_asinh(1.0 / x);
}

double xc_acoth(double x)
{
    double a = xc_fabs(x);
    if (a < 1.0) return NAN;
    return xc_copysign(0.5*xc_log1p(2.0/(a-1.0)),x);
}
