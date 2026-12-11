/* SPDX-License-Identifier: MIT */
#include "xcal.h"
#include <limits.h>

static uint64_t magnitude(int64_t x) { return x < 0 ? (uint64_t)(-(x + 1)) + 1 : (uint64_t)x; }
static int32_t round_sat(uint64_t mag, unsigned shift, int negative) {
    uint64_t q = mag >> shift;
    uint64_t rem = mag & ((UINT64_C(1) << shift) - 1);
    uint64_t half = UINT64_C(1) << (shift - 1);
    q += (rem > half || (rem == half && (q & 1)));
    if (negative) {
        if (q >= UINT64_C(2147483648))
            return INT32_MIN;
        return -(int32_t)q;
    }
    return q > INT32_MAX ? INT32_MAX : (int32_t)q;
}
int32_t xcal_ref_mac(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    unsigned f = xcal_fraction(fmt);
    int64_t z = (int64_t)a * b + (int64_t)c * (INT64_C(1) << f);
    return round_sat(magnitude(z), f, z < 0);
}
int32_t xcal_ref_diff(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    int64_t d = (int64_t)a - b;
    int64_t z = d * c; /* bounded by (2^32-1)*2^31 < 2^63 */
    return round_sat(magnitude(z), xcal_fraction(fmt), z < 0);
}
int32_t xcal_ref_trap(int32_t a, int32_t b, int32_t c, unsigned fmt) {
    int64_t sum = (int64_t)a + b;
    /* Positive 2^63 is possible. Unsigned magnitudes preserve this endpoint. */
    uint64_t mag = magnitude(sum) * magnitude(c);
    return round_sat(mag, xcal_fraction(fmt) + 1, (sum < 0) != (c < 0));
}
uint32_t xcal_ref_sqrt(uint32_t a, unsigned fmt) {
    unsigned f = xcal_fraction(fmt);
    uint64_t n = (uint64_t)a << f, result = 0;
    unsigned digits = (32 + f + 1) / 2;
    uint64_t bit = UINT64_C(1) << (2 * (digits - 1));
    for (; bit; bit >>= 2) {
        if (n >= result + bit) {
            n -= result + bit;
            result = (result >> 1) + bit;
        } else
            result >>= 1;
    }
    return (uint32_t)result;
}
uint32_t xcal_newton_sqrt(uint32_t a, unsigned fmt) {
    if (!a)
        return 0;
    uint64_t n = (uint64_t)a << xcal_fraction(fmt), t = n;
    unsigned bits = 0;
    while (t) {
        ++bits;
        t >>= 1;
    }
    uint64_t x = UINT64_C(1) << ((bits + 1) / 2);
    for (;;) {
        uint64_t y = (x + n / x) / 2;
        if (y >= x)
            return (uint32_t)x;
        x = y;
    }
}
int xcal_ref_execute(uint32_t insn, uint32_t a, uint32_t b, uint32_t c, uint32_t *out) {
    unsigned op = (insn >> 12) & 7, fmt = (insn >> 25) & 3;
    if ((insn & 127) != 0x0b || op > 5 || (op >= 4 && fmt != 0))
        return -1;
    if (op == 3 && (((insn >> 20) & 31) || ((insn >> 27) & 31)))
        return -1;
    switch (op) {
    case 0:
        *out = (uint32_t)xcal_ref_mac((int32_t)a, (int32_t)b, (int32_t)c, fmt);
        break;
    case 1:
        *out = (uint32_t)xcal_ref_diff((int32_t)a, (int32_t)b, (int32_t)c, fmt);
        break;
    case 2:
        *out = (uint32_t)xcal_ref_trap((int32_t)a, (int32_t)b, (int32_t)c, fmt);
        break;
    case 4:
        *out = (uint32_t)((uint64_t)a * b + c);
        break;
    case 5:
        *out = (uint32_t)(((uint64_t)a * b + c) >> 32);
        break;
    default:
        *out = xcal_ref_sqrt(a, fmt);
        break;
    }
    return 0;
}
