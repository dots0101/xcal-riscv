/* SPDX-License-Identifier: MIT
 * Fixed-point rectangular splitting for reduced atan and exp. All inner
 * operations use unsigned base-2^32 digits; one absolute error bound replaces
 * per-term normalization, allocation and directed floating-point rounding.
 */
#include "xc_interval_internal.h"
#include "xc_limb_square.h"
#if defined(XCAL_MP_ACC_MMIO) || (defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE)
#include "xc_mp_acc.h"
#endif
#include <string.h>

enum { FIXED_WORDS = 50, FIXED_BLOCK = 8 };

/* floor(a*b/2^(32*n)), with nonoverlapping result. The exact product uses
 * the same software square or XACC integer product as arbitrary precision. */
static void fixed_mul(uint32_t *r, const uint32_t *a, const uint32_t *b, unsigned n) {
    uint32_t product[2 * FIXED_WORDS];
#if defined(XCAL_MP_ACC_MMIO) || (defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE)
    if (!xc_mp_acc_multiply(product, a, n, b, n))
#endif
    {
        if (a == b)
            xc_limb_square(product, a, n);
        else {
            uint64_t carry = 0;
            for (unsigned j = 0; j < n; ++j) {
                uint64_t t = (uint64_t)a[0] * b[j] + carry;
                product[j] = (uint32_t)t;
                carry = t >> 32;
            }
            product[n] = (uint32_t)carry;
            for (unsigned i = 1; i < n; ++i) {
                carry = 0;
                for (unsigned j = 0; j < n; ++j) {
                    uint64_t t = (uint64_t)a[i] * b[j] + product[i + j] + carry;
                    product[i + j] = (uint32_t)t;
                    carry = t >> 32;
                }
                product[i + n] = (uint32_t)carry;
            }
        }
    }
    memcpy(r, product + n, n * sizeof(*r));
}

/* With v=floor((2^32-1)/d), 0 < 2^32/d-v <= 1. For t<2^32,
 * floor(t*v/2^32) is therefore the exact quotient or one less. One correction
 * gives both quotient and remainder without a second divider transaction. */
static unsigned fixed_quotient(unsigned t, unsigned d, uint32_t inverse, unsigned *remainder) {
    unsigned q = (unsigned)(((uint64_t)t * inverse) >> 32);
    unsigned r = t - q * d;
    if (r >= d) {
        ++q;
        r -= d;
    }
    *remainder = r;
    return q;
}

/* Denominators are below 2^16. A single 32-bit division prepares the reciprocal
 * for every half-word, avoiding both software 64-bit division and paired
 * DIVU/REMU iterations on T4. a==NULL represents the exact value one. */
static void fixed_div(uint32_t *r, const uint32_t *a, unsigned d, unsigned n) {
    unsigned remainder = a ? 0 : 1;
    uint32_t inverse = UINT32_MAX / d;
    for (unsigned i = n; i-- > 0;) {
        uint32_t word = a ? a[i] : 0;
        unsigned t = (remainder << 16) | (word >> 16);
        unsigned high = fixed_quotient(t, d, inverse, &remainder);
        t = (remainder << 16) | (word & 65535u);
        r[i] = (high << 16) | fixed_quotient(t, d, inverse, &remainder);
    }
}
static void fixed_factorial_div(uint32_t *r, const uint32_t *a, unsigned first, unsigned count,
                                unsigned n) {
    unsigned product = 1;
    for (unsigned k = 0; k < count; ++k) {
        unsigned divisor = first + k;
        if (product > 65535u / divisor) {
            fixed_div(r, a, product, n);
            a = r;
            product = 1;
        }
        product *= divisor;
    }
    fixed_div(r, a, product, n);
}
static void fixed_add(uint32_t *r, const uint32_t *a, unsigned n, int subtract) {
    uint64_t carry = (unsigned)subtract;
    for (unsigned i = 0; i < n; ++i) {
        uint64_t t = (uint64_t)r[i] + (subtract ? ~a[i] : a[i]) + carry;
        r[i] = (uint32_t)t;
        carry = t >> 32;
    }
}

static int fixed_series(xi *result, const xi *q, xi_precision p, int exponential) {
    unsigned n = (unsigned)((p.bits + 31) / 32), bits = 32 * n;
    if (n > FIXED_WORDS || q->lower.sign || q->upper.expn > -3)
        return XI_ANALYTIC_UNSUPPORTED;
    if (bf_is_zero(&q->upper))
        return xi_integer(result, exponential);
    unsigned contraction = (exponential ? 1 : 2) *
                           (q->upper.expn < -(slimb_t)bits ? bits : (unsigned)-q->upper.expn);
    unsigned terms = (bits + contraction - 1) / contraction;
    if (exponential) {
        unsigned tail_bits = 0;
        terms = 0;
        while (tail_bits < bits + 1) {
            ++terms;
            tail_bits += contraction + 31u - (unsigned)__builtin_clz(terms);
        }
    }
    unsigned block = terms < 40 ? 4 : FIXED_BLOCK;
    terms = (terms + block - 1) / block * block;
    uint32_t x[FIXED_WORDS] = {0}, powers[FIXED_BLOCK][FIXED_WORDS];
    uint32_t sum[FIXED_WORDS] = {0}, polynomial[FIXED_WORDS], term[FIXED_WORDS];
    bf_t value, error, width;
    bf_t *v[] = {&value, &error, &width};
    for (unsigned i = 0; i < 3; ++i)
        bf_init(&p.context->bf, v[i]);
    int s = 0;
    /* Align the normalized binary significand directly, discarding bits
     * below the fixed-point grid. No temporary big integer is needed. */
    if (!bf_is_zero(&q->lower) && q->lower.expn > -(slimb_t)bits) {
        int shift = (int)bits + (int)q->lower.expn - 32 * (int)q->lower.len;
        for (unsigned i = 0; i < n; ++i) {
            int position = 32 * (int)i - shift;
            unsigned offset = (unsigned)position & 31u;
            int index = (position - (int)offset) / 32;
            if (index >= 0 && (unsigned)index < q->lower.len)
                x[i] = q->lower.tab[index] >> offset;
            if (offset && index + 1 >= 0 && (unsigned)(index + 1) < q->lower.len)
                x[i] |= q->lower.tab[index + 1] << (32 - offset);
        }
    }
    if (!s) {
        if (exponential)
            memcpy(powers[0], x, n * sizeof(*x));
        else
            fixed_mul(powers[0], x, x, n);
        for (unsigned j = 1; j < block; ++j)
            fixed_mul(powers[j], powers[j - 1], powers[0], n);
        /* H(z)=1/3-z/5+z^2/7-...; atan(x)=x-x^3*H(x^2).
         * Even block lengths keep every block positive. z<=1/64 ensures
         * alternating partial sums cannot underflow unsigned storage.
         * For exp, H(x)=1/2!+x/3!+...; exp(x)=1+x+x^2*H(x).
         * Factoring each block's factorial leaves only small divisions. */
        for (unsigned b = terms / block; b-- > 0;) {
            unsigned first = exponential ? b * block + 2 : 2 * b * block + 3;
            fixed_div(polynomial, NULL, first, n);
            for (unsigned j = 1; j < block; ++j) {
                if (exponential)
                    fixed_factorial_div(term, powers[j - 1], first, j + 1, n);
                else
                    fixed_div(term, powers[j - 1], first + 2 * j, n);
                fixed_add(polynomial, term, n, exponential ? 0 : j & 1);
            }
            if (b + 1 < terms / block) {
                fixed_mul(term, sum, powers[block - 1], n);
                if (exponential)
                    fixed_factorial_div(term, term, first, block, n);
                memcpy(sum, term, n * sizeof(*sum));
                fixed_add(sum, polynomial, n, 0);
            } else
                memcpy(sum, polynomial, n * sizeof(*sum));
        }
        fixed_mul(term, sum, powers[0], n);
        fixed_mul(sum, term, x, n);
        fixed_add(x, sum, n, !exponential);
        s = bf_resize(&value, n);
        if (!s) {
            memcpy(value.tab, x, n * sizeof(*x));
            value.sign = 0;
            value.expn = 0;
            s = bf_normalize_and_round(&value, BF_PREC_INF, BF_RNDN);
            if (!s && exponential)
                s = bf_add_si(&value, &value, 1, BF_PREC_INF, BF_RNDN);
        }
    }
    /* Let u=2^(-32n). Input truncation costs <u. Each fixed product or
     * division costs <u, and all multiplicands and partial sums are <=1.
     * There are <8N rounded operations and every recurrence coefficient is
     * <=1. Reused powers accumulate at most N*u and each polynomial at most
     * 8N*u, giving <32N^2*u including reconstruction. Both tails are <u:
     * atan's is <q^(2N), and exp's is <2*q^N/N!. 64N^2*u covers both.
     * Input uncertainty is separate: |atan'|<=1 and exp(q)<2. */
    if (!s)
        s = bf_set_ui(&error, 64 * (uint64_t)terms * terms);
    if (!s)
        s = bf_mul_2exp(&error, -(slimb_t)bits, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_sub(&width, &q->upper, &q->lower, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
    if (!s && exponential)
        s = bf_mul_2exp(&width, 1, BF_PREC_INF, BF_RNDN);
    if (!s) {
        s = bf_add(&error, &error, &width, p.bits, BF_RNDU);
        s |= bf_sub(&result->lower, &value, &error, p.bits, BF_RNDD);
        s |= bf_add(&result->upper, &value, &error, p.bits, BF_RNDU);
        s &= ~BF_ST_INEXACT;
    }
    for (unsigned i = 0; i < 3; ++i)
        bf_delete(v[i]);
    return s;
}

int xi_atan_series(xi *result, const xi *q, xi_precision p) {
    return fixed_series(result, q, p, 0);
}

int xi_exp_series(xi *result, const xi *q, xi_precision p) {
    return fixed_series(result, q, p, 1);
}
