/* SPDX-License-Identifier: MIT */
#ifndef XC_MATH_H
#define XC_MATH_H
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* Binary64 elementary math, round-to-nearest, no system-libm dependency. */
double xc_exp(double x);
double xc_exp2(double x);
double xc_expm1(double x);
double xc_log(double x);
double xc_log2(double x);
double xc_log10(double x);
double xc_log1p(double x);
double xc_pow(double x, double y);
/* Correctly rounded x*y+z, with one final rounding, including subnormals. */
double xc_fma(double x, double y, double z);
double xc_sqrt(double x);
double xc_cbrt(double x);
double xc_sin(double x);
double xc_cos(double x);
double xc_tan(double x);
double xc_asin(double x);
double xc_acos(double x);
double xc_atan(double x);
double xc_atan2(double x, double y);
double xc_sinh(double x);
double xc_cosh(double x);
double xc_tanh(double x);
double xc_asinh(double x);
double xc_acosh(double x);
double xc_atanh(double x);
double xc_hypot(double x, double y);
double xc_floor(double x);
double xc_ceil(double x);
double xc_trunc(double x);
double xc_round(double x);
double xc_fabs(double x);
double xc_copysign(double x, double y);
double xc_fmod(double x, double y);
double xc_remainder(double x, double y);
double xc_remquo(double x, double y, int *quo);
double xc_scalbn(double x, int n);
double xc_scalbln(double x, long n);
double xc_frexp(double x, int *exponent);
double xc_ldexp(double x, int n);
double xc_nextafter(double x, double y);
double xc_fmax(double x, double y);
double xc_fmin(double x, double y);
double xc_fdim(double x, double y);
double xc_rootn(double x, int32_t n);
double xc_powi(double x, int32_t n);
double xc_logbase(double x, double base);
double xc_sec(double x);
double xc_csc(double x);
double xc_cot(double x);
double xc_asec(double x);
double xc_acsc(double x);
double xc_acot(double x);
double xc_sech(double x);
double xc_csch(double x);
double xc_coth(double x);
double xc_asech(double x);
double xc_acsch(double x);
double xc_acoth(double x);
#ifdef __cplusplus
}
#endif
#endif
