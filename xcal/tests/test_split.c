/* SPDX-License-Identifier: MIT */
// Compare the native kernel against ordinary RV32IM multiplication.
// Operands contain 32-bit little-endian words. No hardware extension is
// used in the reference. The target process returns nonzero on any failure.
#include <stdint.h>
#include "xc_mp_acc.h"
static uint32_t seed = 0x4c618ec3u;
static uint32_t nextword(unsigned k, unsigned i) {
    seed ^= seed << 13;
    seed ^= seed >> 17;
    seed ^= seed << 5;
    if (k == 0)
        return UINT32_MAX;
    if (k == 1)
        return 0;
    if (k == 2)
        return i % 7 ? 0 : 1u << (seed & 31);
    return seed;
}
__attribute__((noinline)) static void reference(uint32_t *r, uint32_t *a, unsigned an, uint32_t *b,
                                                unsigned bn) {
    for (unsigned k = 0; k < an + bn; k++)
        r[k] = 0;
    for (unsigned i = 0; i < an; i++) {
        uint64_t carry = 0;
        for (unsigned j = 0; j < bn; j++) {
            uint64_t t = (uint64_t)a[i] * b[j] + r[i + j] + carry;
            r[i + j] = (uint32_t)t;
            carry = t >> 32;
        }
        r[i + bn] = (uint32_t)carry;
    }
}
int main(void) {
    unsigned sizes[] = {2, 12, 13, 16, 64, 65, 66, 68, 72, 80};
    uint32_t a[81], b[81], buf[164], ref[162];
    unsigned cases = 0;
    for (unsigned x = 0; x < 10; x++)
        for (unsigned y = 0; y < 10; y++) {
            unsigned n = sizes[x], m = sizes[y];
            if (n < 65 && m < 65)
                continue;
            for (unsigned p = 0; p < 4; p++) {
                for (unsigned i = 0; i < n; i++)
                    a[i] = nextword(p, i);
                for (unsigned j = 0; j < m; j++)
                    b[j] = nextword(p, j);
                for (unsigned square = 0; square <= ((unsigned)(n == m)); square++) {
                    uint32_t *r = square ? a : b;
                    reference(ref, a, n, r, m);
                    for (unsigned k = 0; k < n + m + 2; k++)
                        buf[k] = 0x5a5aa5a5;
                    if (!xc_mp_acc_multiply(buf + 1, a, n, r, m))
                        return 1;
                    if (buf[0] != 0x5a5aa5a5 || buf[n + m + 1] != 0x5a5aa5a5)
                        return 2;
                    for (unsigned k = 0; k < n + m; k++)
                        if (ref[k] != buf[k + 1])
                            return 3;
                    cases++;
                }
            }
        }
    if (xc_mp_acc_multiply(buf + 1, a, 81, b, 65) || xc_mp_acc_multiply(buf + 1, a, 65, b, 81))
        return 4;
    return cases == 320 ? 0 : 5;
}
