/* SPDX-License-Identifier: MIT */
#include "xc_acc.h"
#include <limits.h>

enum {
    NAN_SEEN = 1,
    INVALID = 2,
    POS_INF = 4,
    NEG_INF = 8,
    POS_ZERO = 16,
    NEG_ZERO = 32,
    NONZERO = 64
};
static const uint64_t FRAC = UINT64_C(0xfffffffffffff);
static const uint64_t QNAN = UINT64_C(0x7ff8000000000000);

void xc_acc_clear(xc_acc *s) {
    for (unsigned i = 0; i < XC_ACC_WORDS; ++i)
        s->word[i] = 0;
    s->count = s->special = s->flags = s->operand_lo = s->operand_hi = 0;
}

/* 53 by 53 multiplication without a host __int128 dependency. */
static void product53(uint64_t a, uint64_t b, uint32_t p[4]) {
    uint32_t al = (uint32_t)a, bl = (uint32_t)b;
    uint32_t ah = (uint32_t)(a >> 32), bh = (uint32_t)(b >> 32);
    uint64_t t = (uint64_t)al * bl;
    p[0] = (uint32_t)t;
    t = (uint64_t)ah * bl + (t >> 32);
    uint32_t mid = (uint32_t)t, high = (uint32_t)(t >> 32);
    t = (uint64_t)al * bh + mid;
    p[1] = (uint32_t)t;
    t = (uint64_t)ah * bh + high + (t >> 32);
    p[2] = (uint32_t)t;
    p[3] = (uint32_t)(t >> 32);
}

int xc_acc_product_bits(xc_acc *s, uint64_t a, uint64_t b) {
    if (s->count == UINT32_MAX) {
        s->special |= NAN_SEEN | INVALID;
        return -1;
    }
    ++s->count;
    unsigned ea = (unsigned)(a >> 52) & 2047, eb = (unsigned)(b >> 52) & 2047;
    uint64_t ma = a & FRAC, mb = b & FRAC;
    unsigned neg = (unsigned)((a ^ b) >> 63);
    int na = ea == 2047 && ma, nb = eb == 2047 && mb;
    if (na || nb) {
        s->special |= NAN_SEEN;
        if ((na && !(ma & (UINT64_C(1) << 51))) || (nb && !(mb & (UINT64_C(1) << 51))))
            s->special |= INVALID;
        return 0;
    }
    if (ea == 2047 || eb == 2047) {
        if ((!ea && !ma) || (!eb && !mb))
            s->special |= NAN_SEEN | INVALID;
        else
            s->special |= neg ? NEG_INF : POS_INF;
        return 0;
    }
    if ((!ea && !ma) || (!eb && !mb)) {
        s->special |= neg ? NEG_ZERO : POS_ZERO;
        return 0;
    }
    s->special |= NONZERO;
    if (ea)
        ma |= UINT64_C(1) << 52;
    else
        ea = 1;
    if (eb)
        mb |= UINT64_C(1) << 52;
    else
        eb = 1;
    unsigned shift = ea + eb - 2, index = shift / 32, rem = shift % 32;
    uint32_t p[4], q[5];
    product53(ma, mb, p);
    uint32_t carry = 0;
    for (unsigned i = 0; i < 4; ++i) {
        uint64_t t = ((uint64_t)p[i] << rem) | carry;
        q[i] = (uint32_t)t;
        carry = (uint32_t)(t >> 32);
    }
    q[4] = carry;
    carry = 0;
    for (unsigned i = 0; i < 5 || carry; ++i) {
        uint32_t v = i < 5 ? q[i] : 0;
        if (index + i >= XC_ACC_WORDS)
            break; /* discarded two's-complement sign carry */
        uint32_t old = s->word[index + i];
        if (neg) {
            uint64_t sub = (uint64_t)v + carry;
            s->word[index + i] = old - (uint32_t)sub;
            carry = (uint32_t)((uint64_t)old < sub);
        } else {
            uint64_t t = (uint64_t)old + v + carry;
            s->word[index + i] = (uint32_t)t;
            carry = (uint32_t)(t >> 32);
        }
    }
    return 0;
}

static unsigned bit_at(const uint32_t *w, unsigned b) {
    return b < 32 * XC_ACC_WORDS ? (w[b / 32] >> (b % 32)) & 1u : 0;
}
static unsigned any_below(const uint32_t *w, unsigned bit) {
    unsigned full = bit / 32, rem = bit % 32;
    for (unsigned i = 0; i < full && i < XC_ACC_WORDS; ++i)
        if (w[i])
            return 1;
    return rem && full < XC_ACC_WORDS && (w[full] & ((UINT32_C(1) << rem) - 1));
}
static uint64_t shifted64(const uint32_t *w, unsigned bit) {
    unsigned idx = bit / 32, rem = bit % 32;
    uint64_t v = idx < XC_ACC_WORDS ? w[idx] : 0;
    if (idx + 1 < XC_ACC_WORDS)
        v |= (uint64_t)w[idx + 1] << 32;
    v >>= rem;
    if (rem && idx + 2 < XC_ACC_WORDS)
        v |= (uint64_t)w[idx + 2] << (64 - rem);
    return v;
}
static uint64_t overflow(unsigned neg, enum xc_round mode) {
    int inf =
        mode == XC_RNE || mode == XC_RMM || (mode == XC_RUP && !neg) || (mode == XC_RDN && neg);
    return (uint64_t)neg << 63 |
           (inf ? UINT64_C(0x7ff0000000000000) : UINT64_C(0x7fefffffffffffff));
}

uint64_t xc_acc_round_bits(xc_acc *s, enum xc_round mode) {
    s->flags = 0;
    if ((unsigned)mode > XC_RMM || (s->special & INVALID) ||
        (s->special & (POS_INF | NEG_INF)) == (POS_INF | NEG_INF)) {
        s->flags = XC_NV;
        return QNAN;
    }
    if (s->special & NAN_SEEN)
        return QNAN;
    if (s->special & (POS_INF | NEG_INF))
        return ((s->special & NEG_INF) ? UINT64_C(0x8000000000000000) : 0) |
               UINT64_C(0x7ff0000000000000);
    unsigned neg = s->word[XC_ACC_WORDS - 1] >> 31, carry = neg;
    uint32_t mag[XC_ACC_WORDS];
    int high = -1;
    for (unsigned i = 0; i < XC_ACC_WORDS; ++i) {
        uint64_t t = (uint64_t)(neg ? ~s->word[i] : s->word[i]) + carry;
        mag[i] = (uint32_t)t;
        carry = (uint32_t)(t >> 32);
        if (mag[i])
            high = (int)i;
    }
    if (high < 0) {
        unsigned only_negative_zero = (s->special & (POS_ZERO | NEG_ZERO | NONZERO)) == NEG_ZERO;
        unsigned cancellation = (s->special & NONZERO) ||
                                ((s->special & (POS_ZERO | NEG_ZERO)) == (POS_ZERO | NEG_ZERO));
        return (uint64_t)(only_negative_zero || (cancellation && mode == XC_RDN)) << 63;
    }
    uint32_t top = mag[high];
    unsigned k = 0;
    while (top >> 1) {
        top >>= 1;
        ++k;
    }
    unsigned h = (unsigned)high * 32 + k;
    int exponent = (int)h - 1125;
    if (exponent >= 2047) {
        s->flags = XC_OF | XC_NX;
        return overflow(neg, mode);
    }
    unsigned cut = exponent <= 0 ? 1074u : h - 52;
    uint64_t q = shifted64(mag, cut);
    unsigned guard = bit_at(mag, cut - 1), sticky = any_below(mag, cut - 1);
    unsigned inexact = guard || sticky;
    unsigned inc = (mode == XC_RNE && guard && (sticky || (q & 1))) || (mode == XC_RMM && guard) ||
                   (mode == XC_RUP && !neg && inexact) || (mode == XC_RDN && neg && inexact);
    q += inc;
    if (exponent <= 0) {
        exponent = q > FRAC ? 1 : 0;
        if (inexact)
            s->flags = XC_NX | (exponent == 0 ? XC_UF : 0);
    } else {
        if (q & (UINT64_C(1) << 53)) {
            q >>= 1;
            ++exponent;
        }
        if (exponent >= 2047) {
            s->flags = XC_OF | XC_NX;
            return overflow(neg, mode);
        }
        if (inexact)
            s->flags = XC_NX;
    }
    return (uint64_t)neg << 63 | (uint64_t)exponent << 52 | (q & FRAC);
}

int xc_acc_execute(xc_acc *s, uint32_t insn, uint32_t a, uint32_t b, uint32_t *out) {
    unsigned op = (insn >> 12) & 7, rm = insn >> 25, rs1 = (insn >> 15) & 31,
             rs2 = (insn >> 20) & 31;
    if ((insn & 127) != 0x2b || op == 7 || (op != 3 && op != 4 && rm) ||
        ((op == 3 || op == 4) && (rm > 4 || rs1 || rs2)) || (op == 0 && (rs1 || rs2)) ||
        (op == 5 && rs2) || ((op == 5 || op == 6) && a >= XC_ACC_STATE_WORDS))
        return -1;
    *out = 0;
    switch (op) {
    case 0:
        xc_acc_clear(s);
        break;
    case 1:
        s->operand_lo = a;
        s->operand_hi = b;
        break;
    case 2:
        xc_acc_product_bits(s, (uint64_t)s->operand_hi << 32 | s->operand_lo,
                            (uint64_t)b << 32 | a);
        break;
    case 3:
    case 4: {
        uint64_t r = xc_acc_round_bits(s, (enum xc_round)rm);
        *out = op == 3 ? (uint32_t)r : (uint32_t)(r >> 32);
        break;
    }
    case 5:
    case 6: {
        uint32_t *v = a < XC_ACC_WORDS        ? &s->word[a]
                      : a == XC_ACC_WORDS     ? &s->count
                      : a == XC_ACC_WORDS + 1 ? &s->special
                      : a == XC_ACC_WORDS + 2 ? &s->flags
                      : a == XC_ACC_WORDS + 3 ? &s->operand_lo
                                              : &s->operand_hi;
        if (op == 5)
            *out = *v;
        else
            *v = b;
        break;
    }
    }
    return 0;
}

double xc_dot64_sw(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                   unsigned *flags) {
    xc_acc s;
    xc_acc_clear(&s);
    if ((n && (!x || !y)) || n > UINT32_MAX) {
        if (flags)
            *flags = XC_NV;
        return xc_bits_double(QNAN);
    }
    for (size_t i = 0; i < n; ++i) {
        xc_acc_product_bits(&s, xc_double_bits(*x), xc_double_bits(*y));
        if (i + 1 < n) {
            x += sx;
            y += sy;
        }
    }
    uint64_t v = xc_acc_round_bits(&s, XC_RNE);
    if (flags)
        *flags = s.flags;
    return xc_bits_double(v);
}
double xc_dot64(const double *x, ptrdiff_t sx, const double *y, ptrdiff_t sy, size_t n,
                unsigned *flags) {
#if defined(XCAL_BENCH_REDUCTION)
    /* Benchmark-only alternatives, intentionally DIFFERENT numerical
     * contracts. Do not enable when promising exact-dot API semantics.
     * 1 = sequential binary64; 2 = Neumaier compensated rounded products.
     * Neither reports IEEE exception flags. */
    if (flags)
        *flags = 0;
#if XCAL_BENCH_REDUCTION >= 5
    extern double xc_fma_dot(const double *, ptrdiff_t, const double *, ptrdiff_t, size_t);
    return xc_fma_dot(x, sx, y, sy, n);
#elif XCAL_BENCH_REDUCTION >= 3
    extern double xc_xsum_dot(const double *, ptrdiff_t, const double *, ptrdiff_t, size_t);
    return xc_xsum_dot(x, sx, y, sy, n);
#else
    double sum = 0, correction = 0;
    for (size_t i = 0; i < n; ++i) {
        double term = (*x) * (*y), next = sum + term;
#if XCAL_BENCH_REDUCTION == 2
        double as = xc_bits_double(xc_double_bits(sum) & ~(UINT64_C(1) << 63));
        double at = xc_bits_double(xc_double_bits(term) & ~(UINT64_C(1) << 63));
        correction += as >= at ? (sum - next) + term : (term - next) + sum;
#endif
        sum = next;
        if (i + 1 < n) {
            x += sx;
            y += sy;
        }
    }
    return sum + correction;
#endif
#elif defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    if ((n && (!x || !y)) || n > UINT32_MAX) {
        if (flags)
            *flags = XC_NV;
        return xc_bits_double(QNAN);
    }
    xc_acc_hw_clear();
    for (size_t i = 0; i < n; ++i) {
        xc_acc_hw_product(xc_double_bits(*x), xc_double_bits(*y));
        if (i + 1 < n) {
            x += sx;
            y += sy;
        }
    }
    uint64_t v = xc_acc_hw_round();
    if (flags)
        *flags = xc_acc_hw_get(XC_ACC_WORDS + 2);
    return xc_bits_double(v);
#else
    return xc_dot64_sw(x, sx, y, sy, n, flags);
#endif
}
double xc_sum64(const double *x, ptrdiff_t stride, size_t n, unsigned *flags) {
    const double one = 1;
    return xc_dot64(x, stride, &one, 0, n, flags);
}
