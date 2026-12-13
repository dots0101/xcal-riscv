/* SPDX-License-Identifier: MIT
 * Matched RV32 software comparator: TwoProduct, optional floating expansion,
 * and the unmodified public xsum accumulator. FMA executes in target libm.
 * The linker wraps only xc_dot64; the solver and certificate are unchanged. */
#include "xc_acc.h"
#include "xc_math.h"
#include "xsum.h"

#ifndef EXPANSION
#define EXPANSION 0
#endif
_Static_assert(EXPANSION >= 0 && EXPANSION <= 8, "expansion length");

static inline uint64_t magnitude(double x) {
    return xc_double_bits(x) & UINT64_C(0x7fffffffffffffff);
}

static void insert(double *expansion, double x, xsum_small_accumulator *tail, int *active) {
    if (!magnitude(x))
        return;
    for (unsigned k = 0; k < EXPANSION; ++k) {
        double a = expansion[k];
        if (magnitude(a) < magnitude(x)) {
            double t = a;
            a = x;
            x = t;
        }
        double sum = a + x;
        x -= sum - a; /* FastTwoSum: |a| >= |x|, with no overflow. */
        expansion[k] = sum;
        if (!magnitude(x))
            return;
    }
    if (!*active) {
        xsum_small_init(tail);
        *active = 1;
    }
    xsum_small_add1(tail, x);
}

double __wrap_xc_dot64(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                       unsigned *flags) {
    const double *original_x = x, *original_y = y;
    if (flags || n > UINT32_MAX)
        return xc_dot64_sw(x, sx, y, sy, n, flags);
    double expansion[EXPANSION + 1] = {0};
    xsum_small_accumulator tail;
    int active = 0;
    for (size_t i = 0; i < n; ++i) {
        uint64_t a = xc_double_bits(*x), b = xc_double_bits(*y);
        int ea = (int)((a >> 52) & 2047), eb = (int)((b >> 52) & 2047);
        int exponent = (ea ? ea : 1) + (eb ? eb : 1) - 2046;
        /* Every product error remains representable, including subnormal
         * operands. At most 2^32 products also cannot overflow an expansion.
         * Outside this range, restart the exact full-range reduction. */
        if (ea == 2047 || eb == 2047 ||
            ((exponent < -970 || exponent > 970) && (a << 1) && (b << 1)))
            return xc_dot64_sw(original_x, sx, original_y, sy, n, flags);
        double product = *x * *y;
        double error = xc_fma(*x, *y, -product);
        insert(expansion, product, &tail, &active);
        insert(expansion, error, &tail, &active);
        if (i + 1 < n) {
            x += sx;
            y += sy;
        }
    }
    double result;
    if (!active) {
        double a = 0, b = 0;
        unsigned nonzero = 0;
        for (unsigned k = 0; k < EXPANSION; ++k)
            if (magnitude(expansion[k])) {
                if (!nonzero)
                    a = expansion[k];
                else if (nonzero == 1)
                    b = expansion[k];
                ++nonzero;
            }
        if (nonzero <= 2) {
            result = a + b;
            goto done;
        }
        xsum_small_init(&tail);
    }
    for (unsigned k = 0; k < EXPANSION; ++k)
        xsum_small_add1(&tail, expansion[k]);
    result = xsum_small_round(&tail);
done:
    /* xsum canonicalizes zero; retain the API's sign-of-zero convention. */
    return result == 0 ? xc_dot64_sw(original_x, sx, original_y, sy, n, flags) : result;
}
