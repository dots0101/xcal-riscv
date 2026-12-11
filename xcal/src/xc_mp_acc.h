/* SPDX-License-Identifier: MIT */
#ifndef XC_MP_ACC_H
#define XC_MP_ACC_H
#include <stdint.h>
#ifndef XCAL_MP_ACC_MIN_WORDS
#define XCAL_MP_ACC_MIN_WORDS 24
#endif
/* Keep small products on the ordinary path without a cross-translation-unit
 * call. The exported adapter repeats the check for its direct callers. */
static inline int xc_mp_acc_eligible(uint32_t an, uint32_t bn) {
    return an >= XCAL_MP_ACC_MIN_WORDS && bn >= XCAL_MP_ACC_MIN_WORDS && an <= 63 && bn <= 63;
}
/* Return 1 when the exact product was computed, 0 for the software fallback.
 * The output has an+bn little-endian words and must not overlap the inputs. */
int xc_mp_acc_multiply(uint32_t *result, const uint32_t *a, uint32_t an, const uint32_t *b,
                       uint32_t bn);
#endif
