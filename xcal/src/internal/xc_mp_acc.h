/* SPDX-License-Identifier: MIT */
#ifndef XC_MP_ACC_H
#define XC_MP_ACC_H
#include <stdint.h>
#define XC_MP_ACC_MAX_WORDS 65
/* The packed product has a 65-word operand bound. Native IMAC can
 * finish a bounded fringe without enlarging the accumulator state. */
#if defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE && !defined(XCAL_MP_ACC_MMIO)
#define XC_MP_ACC_LIMIT 80
#else
#define XC_MP_ACC_LIMIT XC_MP_ACC_MAX_WORDS
#endif
#ifndef XCAL_MP_ACC_MIN_WORDS
#ifdef XCAL_MP_ACC_MMIO
#define XCAL_MP_ACC_MIN_WORDS 24
#elif defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
#define XCAL_MP_ACC_MIN_WORDS 2
#else
#define XCAL_MP_ACC_MIN_WORDS 16
#endif
#endif
/* Internal product kernel; the inline entry below checks its size contract. */
void xc_mp_acc_product(uint32_t *result, const uint32_t *a, uint32_t an, const uint32_t *b,
                       uint32_t bn);
/* Return 1 when the exact product was computed, 0 for the software fallback.
 * The output has an+bn little-endian words and must not overlap the inputs. */
static inline int xc_mp_acc_multiply(uint32_t *result, const uint32_t *a, uint32_t an,
                                     const uint32_t *b, uint32_t bn) {
    unsigned minimum = XCAL_MP_ACC_MIN_WORDS;
    if (an < minimum || bn < minimum || an > XC_MP_ACC_LIMIT || bn > XC_MP_ACC_LIMIT)
        return 0;
    xc_mp_acc_product(result, a, an, b, bn);
    return 1;
}
#endif
