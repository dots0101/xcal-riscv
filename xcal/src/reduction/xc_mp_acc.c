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
    unsigned leading = 63u - (unsigned)__builtin_clzll(value);
    uint64_t fraction = (value << (52 - leading)) & UINT64_C(0xfffffffffffff);
    return (uint64_t)(1023 + shift + (int)leading) << 52 | fraction;
}
static unsigned pack(uint64_t *result, const uint32_t *words, unsigned count) {
    unsigned chunks = (count * 32 + 52) / 53, used = 0;
    for (unsigned i = 0; i < chunks; ++i) {
        uint64_t value = chunk(words, count, i * 53);
        if (value)
            result[used++] = i ? encode(value, (int)(i * 53) - 1074) : value;
    }
    return used;
}
typedef struct {
#if !defined(XCAL_MP_ACC_MMIO) && !(defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE)
    xc_acc sum;
    uint64_t left;
#else
    unsigned unused;
#endif
} product_backend;
#ifdef XCAL_MP_ACC_MMIO
#define PRODUCT_DEVICE xc_mmio_device()
#endif
static inline void product_begin(product_backend *device) {
#ifdef XCAL_MP_ACC_MMIO
    (void)device;
    xc_mmio_clear(PRODUCT_DEVICE);
#elif defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)device;
    xc_acc_hw_clear();
#else
    xc_acc_clear(&device->sum);
#endif
}
static inline void product_left(product_backend *device, uint64_t bits) {
#ifdef XCAL_MP_ACC_MMIO
    (void)device;
    PRODUCT_DEVICE.registers[2] = (uint32_t)bits;
    PRODUCT_DEVICE.registers[3] = (uint32_t)(bits >> 32);
#elif defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)device;
    __asm__ volatile(".insn r 0x2b,1,0,x0,%0,%1" ::"r"((uint32_t)bits), "r"((uint32_t)(bits >> 32))
                     : "memory");
#else
    device->left = bits;
#endif
}
static inline void product_right(product_backend *device, uint64_t bits) {
#ifdef XCAL_MP_ACC_MMIO
    (void)device;
    PRODUCT_DEVICE.registers[4] = (uint32_t)bits;
    PRODUCT_DEVICE.registers[5] = (uint32_t)(bits >> 32);
    xc_mmio_command(PRODUCT_DEVICE, 1);
#elif defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)device;
    __asm__ volatile(".insn r 0x2b,2,0,x0,%0,%1" ::"r"((uint32_t)bits), "r"((uint32_t)(bits >> 32))
                     : "memory");
#else
    xc_acc_product_bits(&device->sum, device->left, bits);
#endif
}
static inline uint32_t product_word(product_backend *device, unsigned index) {
#ifdef XCAL_MP_ACC_MMIO
    (void)device;
    PRODUCT_DEVICE.registers[9] = index;
    xc_mmio_command(PRODUCT_DEVICE, 3);
    return PRODUCT_DEVICE.registers[10];
#elif defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)device;
    return xc_acc_hw_get(index);
#else
    return device->sum.word[index];
#endif
}
static uint64_t twice(uint64_t positive) {
    /* The first chunk can be subnormal; shifting its encoding handles the
     * transition into the first normal binade. Normal chunks increase their
     * exponent by one. Their largest possible exponent is only 1005. */
    return positive >> 52 ? positive + (UINT64_C(1) << 52) : positive << 1;
}
void xc_mp_acc_product(uint32_t *result, const uint32_t *a, uint32_t an, const uint32_t *b,
                       uint32_t bn) {
    uint64_t x[40], separate_y[40];
    int square = a == b && an == bn;
    uint64_t *y = square ? x : separate_y;
    /* Scaling each input by 2^-1074 aligns the product with accumulator bit
     * zero. Zero chunks are omitted once during packing, so the quadratic
     * product loop has no per-product zero test. */
    unsigned xn = pack(x, a, an);
    unsigned yn = square ? xn : pack(y, b, bn);
    if (!xn || !yn) {
        for (unsigned i = 0; i < an + bn; ++i)
            result[i] = 0;
        return;
    }
    product_backend device;
    product_begin(&device);
    for (unsigned i = 0; i < xn; ++i) {
        product_left(&device, x[i]);
        if (square) {
            product_right(&device, x[i]);
            if (i + 1 == xn)
                break;
            product_left(&device, twice(x[i]));
        }
        for (unsigned j = square ? i + 1 : 0; j < yn; ++j)
            product_right(&device, y[j]);
    }
    for (unsigned i = 0; i < an + bn; ++i)
        result[i] = product_word(&device, i);
}
