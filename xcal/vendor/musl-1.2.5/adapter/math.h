/* SPDX-License-Identifier: MIT */
#ifndef XC_PORTABLE_MATH_H
#define XC_PORTABLE_MATH_H
#include <float.h>
#include <stdint.h>
_Static_assert(sizeof(double)==8 && DBL_MANT_DIG==53 && DBL_MAX_EXP==1024, "binary64 required");
typedef double double_t;
typedef float float_t;
#define INFINITY (__builtin_inff())
#define NAN (__builtin_nanf(""))
#define HUGE_VAL (__builtin_huge_val())
#define HUGE_VALF (__builtin_huge_valf())
#define isnan(x) __builtin_isnan(x)
#define isinf(x) __builtin_isinf(x)
#define isfinite(x) __builtin_isfinite(x)
#define isnormal(x) __builtin_isnormal(x)
#define signbit(x) __builtin_signbit(x)
#define FP_NAN 0
#define FP_INFINITE 1
#define FP_ZERO 2
#define FP_SUBNORMAL 3
#define FP_NORMAL 4
#define fpclassify(x) __builtin_fpclassify(FP_NAN,FP_INFINITE,FP_NORMAL,FP_SUBNORMAL,FP_ZERO,x)
double exp(double);
double exp2(double);
double expm1(double);
double log(double);
double log2(double);
double log10(double);
double log1p(double);
double pow(double, double);
double sqrt(double);
double cbrt(double);
double sin(double);
double cos(double);
double tan(double);
double asin(double);
double acos(double);
double atan(double);
double atan2(double, double);
double sinh(double);
double cosh(double);
double tanh(double);
double asinh(double);
double acosh(double);
double atanh(double);
double hypot(double, double);
double floor(double);
double ceil(double);
double trunc(double);
double round(double);
double fabs(double);
double copysign(double, double);
double fmod(double, double);
double remainder(double, double);
double remquo(double, double, int *);
double scalbn(double, int);
double scalbln(double, long);
double frexp(double, int *);
double ldexp(double, int);
double nextafter(double, double);
double fmax(double, double);
double fmin(double, double);
double fdim(double, double);
double fma(double,double,double);
#endif
