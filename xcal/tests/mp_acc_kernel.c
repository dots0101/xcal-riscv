/* SPDX-License-Identifier: MIT */
#include "xc_mp_acc.h"
#include "xc_limb_square.h"
#include <stdint.h>
#ifdef __riscv
#include "target_io.h"
#else
#include <stdio.h>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#endif
#endif
#ifndef XC_KERNEL_METHOD
#define XC_KERNEL_METHOD 1
#endif
#ifndef XC_KERNEL_WORDS
#define XC_KERNEL_WORDS 0
#endif
#ifndef XC_KERNEL_SQUARE
#define XC_KERNEL_SQUARE 0
#endif
#ifndef XC_KERNEL_PATTERN
#define XC_KERNEL_PATTERN 0
#endif
_Static_assert(XC_KERNEL_WORDS >= 0 && XC_KERNEL_WORDS <= XC_MP_ACC_MAX_WORDS,
               "kernel operand capacity");
_Static_assert(XC_KERNEL_PATTERN >= 0 && XC_KERNEL_PATTERN <= 3, "known input pattern");
static uint32_t state = UINT32_C(0x73a97b21);
static uint32_t random_word(void) {
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return state;
}
static uint32_t input_word(unsigned index) {
    uint32_t random = random_word();
    if (XC_KERNEL_PATTERN == 1)
        return UINT32_MAX;
    if (XC_KERNEL_PATTERN == 2)
        return 0;
    if (XC_KERNEL_PATTERN == 3)
        return index % 3 ? 0 : UINT32_C(1) << (random % 32);
    return random;
}
#if !XC_KERNEL_METHOD
/* Match the separately compiled hardware adapter: operand values and lengths
 * reach the arithmetic kernel at runtime, including the all-ones pattern. */
__attribute__((noipa)) static void ordinary(uint32_t *out, const uint32_t *a, unsigned an,
                                            const uint32_t *b, unsigned bn) {
    if (a == b && an == bn && an >= 8) {
        xc_limb_square(out, a, an);
        return;
    }
    uint64_t carry = 0;
    for (unsigned i = 0; i < an; ++i) {
        uint64_t product = (uint64_t)a[i] * b[0] + carry;
        out[i] = (uint32_t)product;
        carry = product >> 32;
    }
    out[an] = (uint32_t)carry;
    for (unsigned j = 1; j < bn; ++j) {
        uint64_t carry = 0;
        for (unsigned i = 0; i < an; ++i) {
            uint64_t product = (uint64_t)a[i] * b[j] + out[i + j] + carry;
            out[i + j] = (uint32_t)product;
            carry = product >> 32;
        }
        out[j + an] = (uint32_t)carry;
    }
}
#endif
int main(void) {
#ifdef _WIN32
    _setmode(_fileno(stdout), _O_BINARY);
#endif
    uint32_t a[XC_MP_ACC_MAX_WORDS], b[XC_MP_ACC_MAX_WORDS], out[2 * XC_MP_ACC_MAX_WORDS];
    for (unsigned ni = 1; ni <= (XC_KERNEL_WORDS ? 64 : XC_MP_ACC_MAX_WORDS); ++ni)
        for (unsigned mi = 1; mi <= (XC_KERNEL_WORDS ? 1 : XC_MP_ACC_MAX_WORDS); ++mi) {
            unsigned n = XC_KERNEL_WORDS ? XC_KERNEL_WORDS : ni,
                     m = XC_KERNEL_WORDS ? XC_KERNEL_WORDS : mi;
            for (unsigned i = 0; i < n; ++i)
                a[i] = input_word(i);
            for (unsigned i = 0; i < m; ++i)
                b[i] = input_word(i);
            /* Equal shapes also exercise a genuine aliased square; equal
             * contents in two separate arrays do not select that kernel. */
            unsigned variants = !XC_KERNEL_WORDS && n == m ? 2 : 1;
            for (unsigned square = 0; square < variants; ++square) {
                const uint32_t *right = square || XC_KERNEL_SQUARE ? a : b;
#if XC_KERNEL_METHOD
                if (!xc_mp_acc_multiply(out, a, n, right, m))
                    return 1;
#else
                ordinary(out, a, n, right, m);
#endif
#ifdef __riscv
                target_write(out, (n + m) * sizeof(*out));
#else
                if (fwrite(out, sizeof(*out), n + m, stdout) != n + m)
                    return 2;
#endif
            }
        }
    return 0;
}
