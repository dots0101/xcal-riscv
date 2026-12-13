/* SPDX-License-Identifier: MIT */
#ifndef XC_LIMB_SQUARE_H
#define XC_LIMB_SQUARE_H
#include <stdint.h>

/* Exact base-2^32 square, with nonoverlapping input and 2*n output words.
 * The triangular sum computes each off-diagonal product only once. Doubling
 * that sum and adding the diagonal gives the full square, without rounding,
 * scratch allocation, or a carry wider than uint64_t. */
static inline void xc_limb_square_finish(uint32_t *r, const uint32_t *a, uint32_t n) {
    uint32_t carry = 0;
    for (uint32_t i = 0; i < 2 * n; ++i) {
        uint32_t word = r[i];
        r[i] = (word << 1) | carry;
        carry = word >> 31;
    }
    carry = 0;
    for (uint32_t i = 0; i < n; ++i) {
        uint64_t diagonal = (uint64_t)a[i] * a[i];
        uint64_t lo = (uint64_t)r[2 * i] + (uint32_t)diagonal + carry;
        r[2 * i] = (uint32_t)lo;
        uint64_t hi = (uint64_t)r[2 * i + 1] + (diagonal >> 32) + (lo >> 32);
        r[2 * i + 1] = (uint32_t)hi;
        carry = (uint32_t)(hi >> 32);
    }
}

static inline void xc_limb_square(uint32_t *r, const uint32_t *a, uint32_t n) {
    /* The first triangular row initializes its own output. Every later row
     * reads only words already written, then appends its carry. */
    r[0] = 0;
    uint32_t first_carry = 0;
    for (uint32_t j = 1; j < n; ++j) {
        uint64_t product = (uint64_t)a[0] * a[j] + first_carry;
        r[j] = (uint32_t)product;
        first_carry = (uint32_t)(product >> 32);
    }
    r[n] = first_carry;
    r[2 * n - 1] = 0;
    for (uint32_t i = 1; i + 1 < n; ++i) {
        uint32_t carry = 0;
        for (uint32_t j = i + 1; j < n; ++j) {
            uint64_t t = (uint64_t)a[i] * a[j] + r[i + j] + carry;
            r[i + j] = (uint32_t)t;
            carry = (uint32_t)(t >> 32);
        }
        r[i + n] = carry;
    }
    xc_limb_square_finish(r, a, n);
}
#endif
