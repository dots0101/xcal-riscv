/* SPDX-License-Identifier: MIT */
#ifndef XC_MP_ACC_H
#define XC_MP_ACC_H
#include <stdint.h>
#define XC_MP_ACC_MAX_WORDS 65
#ifndef XCAL_MP_ACC_MIN_WORDS
#ifdef XCAL_MP_ACC_MMIO
#define XCAL_MP_ACC_MIN_WORDS 24
#else
#define XCAL_MP_ACC_MIN_WORDS 16
#endif
#endif
/* Internal product kernel; the inline entry below checks its size contract. */
void xc_mp_acc_product(uint32_t *result, const uint32_t *a, uint32_t an, const uint32_t *b,
                       uint32_t bn);
static inline int xc_mp_acc_eligible(uint32_t an, uint32_t bn) {
    return an >= XCAL_MP_ACC_MIN_WORDS && bn >= XCAL_MP_ACC_MIN_WORDS &&
           an <= XC_MP_ACC_MAX_WORDS && bn <= XC_MP_ACC_MAX_WORDS;
}
/* Return 1 when the exact product was computed, 0 for the software fallback.
 * The output has an+bn little-endian words and must not overlap the inputs. */
static inline int xc_mp_acc_multiply(uint32_t *result, const uint32_t *a, uint32_t an,
                                     const uint32_t *b, uint32_t bn) {
    if (!xc_mp_acc_eligible(an, bn))
        return 0;
    xc_mp_acc_product(result, a, an, b, bn);
    return 1;
}
#endif
