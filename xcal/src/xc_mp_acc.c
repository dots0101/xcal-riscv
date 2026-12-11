/* SPDX-License-Identifier: MIT
 * A multiprecision integer is a sum of exactly representable 53-bit chunks.
 * XACC accumulates every cross product and exposes its integer digits before
 * rounding. This reuses the same RTL without a binary64 precision limit.
 */
#include "xc_mp_acc.h"
#include "xc_acc.h"
#ifdef XCAL_MP_ACC_MMIO
#include "xc_acc_mmio.h"
#endif

static uint64_t chunk(const uint32_t *a, uint32_t n, unsigned first) {
    unsigned word = first / 32, shift = first % 32;
    uint64_t value = a[word];
    if (word + 1 < n)
        value |= (uint64_t)a[word + 1] << 32;
    value >>= shift;
    if (shift && word + 2 < n)
        value |= (uint64_t)a[word + 2] << (64 - shift);
    return value & UINT64_C(0x1fffffffffffff);
}
static uint64_t encode(uint64_t value, int shift) {
    if (!value)
        return 0;
    unsigned leading = 63u - (unsigned)__builtin_clzll(value);
    uint64_t fraction = (value << (52 - leading)) & UINT64_C(0xfffffffffffff);
    return (uint64_t)(1023 + shift + (int)leading) << 52 | fraction;
}
int xc_mp_acc_multiply(uint32_t *result, const uint32_t *a, uint32_t an, const uint32_t *b,
                       uint32_t bn) {
    /* Both inputs fit finite binary64 chunk exponents; the product need not.
     * Larger products retain libbf's ordinary/NTT multiplication path. */
    if (!xc_mp_acc_eligible(an, bn))
        return 0;
    uint64_t x[39], y[39];
    unsigned xn = (an * 32 + 52) / 53, yn = (bn * 32 + 52) / 53;
    /* Scaling each operand by 2^-1022 keeps every nonzero chunk normal,
     * allowing 2016-bit inputs. The exact result starts at accumulator bit
     * 2148 - 2*1022 = 104 (word 3, bit 8). */
    for (unsigned i = 0; i < xn; ++i)
        x[i] = encode(chunk(a, an, i * 53), (int)(i * 53) - 1022);
    for (unsigned i = 0; i < yn; ++i)
        y[i] = encode(chunk(b, bn, i * 53), (int)(i * 53) - 1022);
#ifdef XCAL_MP_ACC_MMIO
    const xc_acc_mmio device = {(volatile uint32_t *)(uintptr_t)UINT32_C(0x60000000)};
    xc_mmio_clear(device);
    for (unsigned i = 0; i < xn; ++i)
        if (x[i]) {
            device.registers[2] = (uint32_t)x[i];
            device.registers[3] = (uint32_t)(x[i] >> 32);
            for (unsigned j = 0; j < yn; ++j)
                if (y[j]) {
                    device.registers[4] = (uint32_t)y[j];
                    device.registers[5] = (uint32_t)(y[j] >> 32);
                    xc_mmio_command(device, 1);
                }
        }
    device.registers[9] = 3;
    xc_mmio_command(device, 3);
    uint32_t lower = device.registers[10];
    for (unsigned i = 0; i < an + bn; ++i) {
        device.registers[9] = 4 + i;
        xc_mmio_command(device, 3);
        uint32_t upper = device.registers[10];
        result[i] = (lower >> 8) | (upper << 24);
        lower = upper;
    }
#elif defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    xc_acc_hw_clear();
    for (unsigned i = 0; i < xn; ++i)
        if (x[i]) {
            __asm__ volatile(".insn r 0x2b,1,0,x0,%0,%1" ::"r"((uint32_t)x[i]),
                             "r"((uint32_t)(x[i] >> 32))
                             : "memory");
            for (unsigned j = 0; j < yn; ++j)
                if (y[j])
                    __asm__ volatile(".insn r 0x2b,2,0,x0,%0,%1" ::"r"((uint32_t)y[j]),
                                     "r"((uint32_t)(y[j] >> 32))
                                     : "memory");
        }
    uint32_t lower = xc_acc_hw_get(3);
    for (unsigned i = 0; i < an + bn; ++i) {
        uint32_t upper = xc_acc_hw_get(4 + i);
        result[i] = (lower >> 8) | (upper << 24);
        lower = upper;
    }
#else
    /* Host/reference validation of packing and full-width readback. */
    xc_acc accumulator;
    xc_acc_clear(&accumulator);
    for (unsigned i = 0; i < xn; ++i)
        if (x[i])
            for (unsigned j = 0; j < yn; ++j)
                if (y[j])
                    xc_acc_product_bits(&accumulator, x[i], y[j]);
    for (unsigned i = 0; i < an + bn; ++i)
        result[i] = (accumulator.word[3 + i] >> 8) | (accumulator.word[4 + i] << 24);
#endif
    return 1;
}
