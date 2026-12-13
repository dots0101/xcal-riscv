/* SPDX-License-Identifier: MIT */
/* Compile-time namespace adaptation; upstream C files are unchanged. */
#ifndef XC_MUSL_RENAME_H
#define XC_MUSL_RENAME_H
#define hidden __attribute__((visibility("hidden")))
/* Legacy libm alias names are outside the explicit xc_* public interface. */
#define weak_alias(old, new)
#define exp xc_exp
#define exp2 xc_exp2
#define expm1 xc_expm1
#define log xc_log
#define log2 xc_log2
#define log10 xc_log10
#define log1p xc_log1p
#define pow xc_pow
#define sqrt xc_sqrt
#define cbrt xc_cbrt
#define sin xc_sin
#define cos xc_cos
#define tan xc_tan
#define asin xc_asin
#define acos xc_acos
#define atan xc_atan
#define atan2 xc_atan2
#define sinh xc_sinh
#define cosh xc_cosh
#define tanh xc_tanh
#define asinh xc_asinh
#define acosh xc_acosh
#define atanh xc_atanh
#define hypot xc_hypot
#define floor xc_floor
#define ceil xc_ceil
#define trunc xc_trunc
#define round xc_round
#define fabs xc_fabs
#define copysign xc_copysign
#define fmod xc_fmod
#define remainder xc_remainder
#define remquo xc_remquo
#define scalbn xc_scalbn
#define scalbln xc_scalbln
#define frexp xc_frexp
#define ldexp xc_ldexp
#define nextafter xc_nextafter
#define fmax xc_fmax
#define fmin xc_fmin
#define fdim xc_fdim
#define fma xc_private_fma
#define __sin xc_private_sin
#define __cos xc_private_cos
#define __tan xc_private_tan
#define __rem_pio2 xc_private_rem_pio2
#define __rem_pio2_large xc_private_rem_pio2_large
#define __expo2 xc_private_expo2
#define __math_divzero xc_private_math_divzero
#define __math_invalid xc_private_math_invalid
#define __math_oflow xc_private_math_oflow
#define __math_uflow xc_private_math_uflow
#define __math_xflow xc_private_math_xflow
#define __exp_data xc_private_exp_data
#define __log_data xc_private_log_data
#define __log2_data xc_private_log2_data
#define __pow_log_data xc_private_pow_log_data
#define __rsqrt_tab xc_private_rsqrt_tab
#endif
