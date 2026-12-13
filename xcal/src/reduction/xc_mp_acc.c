/* SPDX-License-Identifier: MIT
 * A multiprecision integer is a sum of exactly representable 53-bit chunks.
 * XACC accumulates every cross product and exposes its integer digits before
 * rounding. This reuses the same RTL without a binary64 precision limit.
 */
#include "xc_mp_acc.h"
#include "xc_acc.h"
#include "xc_limb_square.h"
#ifdef XCAL_MP_ACC_MMIO
#include "xc_acc_mmio.h"
#endif
#ifndef XCAL_MP_ACC_SQUARE_CHUNKS
#define XCAL_MP_ACC_SQUARE_CHUNKS 13
#endif
#ifndef XCAL_MP_ACC_PRODUCT_CHUNKS
#define XCAL_MP_ACC_PRODUCT_CHUNKS 16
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
    __asm__ volatile(".insn r 0x2b,1,0,x0,%0,%1" ::"r"((uint32_t)bits),
                     "r"((uint32_t)(bits >> 32)));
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
    __asm__ volatile(".insn r 0x2b,2,0,x0,%0,%1" ::"r"((uint32_t)bits),
                     "r"((uint32_t)(bits >> 32)));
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
/* Keep packing storage off the short-product path's stack. */
#if defined(__GNUC__)
__attribute__((noinline))
#endif
static void
product_chunks(uint32_t *result, const uint32_t *a, uint32_t an, const uint32_t *b, uint32_t bn) {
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

#if defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
/* The same triangular identity as xc_limb_square, with each off-diagonal
 * row computed by the multiply/add/carry stream. The O(n) diagonal pass uses
 * ordinary MUL/MULHU: restarting and reading the carry for isolated products
 * would erase the streaming instruction's advantage. */
static void product_square(uint32_t *r, const uint32_t *a, unsigned n) {
    r[0] = 0;
    r[1] = xc_acc_hw_imac_start(a[0], a[1], 0);
    for (unsigned j = 2; j < n; ++j)
        r[j] = xc_acc_hw_imac(a[0], a[j], 0);
    r[n] = xc_acc_hw_get(XC_ACC_CARRY_INDEX);
    r[2 * n - 1] = 0;
    for (unsigned i = 1; i + 1 < n; ++i) {
        unsigned j = i + 1;
        r[i + j] = xc_acc_hw_imac_start(a[i], a[j], r[i + j]);
        for (++j; j < n; ++j)
            r[i + j] = xc_acc_hw_imac(a[i], a[j], r[i + j]);
        r[i + n] = xc_acc_hw_get(XC_ACC_CARRY_INDEX);
    }
    xc_limb_square_finish(r, a, n);
}
#endif

static void product_core(uint32_t *result, const uint32_t *a, uint32_t an, const uint32_t *b,
                         uint32_t bn) {
#if defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    unsigned chunk_threshold =
        a == b && an == bn ? XCAL_MP_ACC_SQUARE_CHUNKS : XCAL_MP_ACC_PRODUCT_CHUNKS;
    if (an < chunk_threshold || bn < chunk_threshold) {
        if (a == b && an == bn && an >= 8) {
            product_square(result, a, an);
            return;
        }
        /* Put the shorter operand outside: the cross products are unchanged,
         * but fewer rows need a carry read. The first row initializes the
         * output; later rows only read words already written by an older row. */
        if (an > bn) {
            const uint32_t *swap = a;
            a = b;
            b = swap;
            unsigned count = an;
            an = bn;
            bn = count;
        }
        result[0] = xc_acc_hw_imac_start(a[0], b[0], 0);
        for (unsigned j = 1; j < bn; ++j)
            result[j] = xc_acc_hw_imac(a[0], b[j], 0);
        result[bn] = xc_acc_hw_get(XC_ACC_CARRY_INDEX);
        for (unsigned i = 1; i < an; ++i) {
            result[i] = xc_acc_hw_imac_start(a[i], b[0], result[i]);
            for (unsigned j = 1; j < bn; ++j)
                result[i + j] = xc_acc_hw_imac(a[i], b[j], result[i + j]);
            result[i + bn] = xc_acc_hw_get(XC_ACC_CARRY_INDEX);
        }
        return;
    }
#endif
    product_chunks(result, a, an, b, bn);
}

#if XC_MP_ACC_LIMIT > XC_MP_ACC_MAX_WORDS
// Add a positive row at the requested offset. Upper digits are initialized
// to zero. Every partial sum is bounded by the full an+bn word product.
static void add_row(uint32_t *r, uint32_t x, const uint32_t *v, unsigned n) {
    r[0] = xc_acc_hw_imac_start(x, v[0], r[0]);
    for (unsigned j = 1; j < n; ++j)
        r[j] = xc_acc_hw_imac(x, v[j], r[j]);
    uint32_t carry = xc_acc_hw_get(XC_ACC_CARRY_INDEX);
    while (carry) {
        uint32_t old = r[n];
        r[n++] = old + carry;
        carry = (uint32_t)(old + carry) < old;
    }
}

void xc_mp_acc_product(uint32_t *r, const uint32_t *a, uint32_t an, const uint32_t *b,
                       uint32_t bn) {
    unsigned al = an > XC_MP_ACC_MAX_WORDS ? XC_MP_ACC_MAX_WORDS : an;
    unsigned bl = bn > XC_MP_ACC_MAX_WORDS ? XC_MP_ACC_MAX_WORDS : bn;
    product_core(r, a, al, b, bl);
    for (unsigned k = al + bl; k < an + bn; ++k)
        r[k] = 0;
    // A*B = Al*Bl + (Ah*B << 32al) + (Bh*Al << 32bl).
    for (unsigned i = al; i < an; ++i)
        add_row(r + i, a[i], b, bn);
    for (unsigned j = bl; j < bn; ++j)
        add_row(r + j, b[j], a, al);
}

#else
void xc_mp_acc_product(uint32_t *r, const uint32_t *a, uint32_t an, const uint32_t *b,
                       uint32_t bn) {
    product_core(r, a, an, b, bn);
}
#endif
