/* SPDX-License-Identifier: MIT
 * Arbitrary precision elementary compositions and generic quadrature on libbf.
 * libbf primitives retain their upstream licenses and authorship. */
#include "xc_mp.h"
#include "xc_gauss_internal.h"
#include "xc_interval_internal.h"
#include <stdlib.h>
#include <string.h>
#define R BF_RNDN
#define BFMASK (BF_ST_INVALID_OP | BF_ST_DIVIDE_ZERO | BF_ST_OVERFLOW | BF_ST_MEM_ERROR)
#ifndef XC_MP_CACHE_NODES
#define XC_MP_CACHE_NODES 1
#endif
#ifndef XC_MP_CACHE_MAX_BYTES
#define XC_MP_CACHE_MAX_BYTES (1024u * 1024u)
#endif
#define QUAD_BUCKETS 512u
typedef struct quad_node_entry {
    struct quad_node_entry *next;
    limb_t precision;
    uint32_t k;
    unsigned level;
    int status;
    bf_t x, weight;
} quad_node_entry;
typedef struct {
    quad_node_entry *buckets[QUAD_BUCKETS];
    size_t bytes;
} quad_node_cache;
/* Includes 16-byte alignment and the target allocator's block header. */
static size_t cache_allocation_cost(size_t n) { return n ? ((n + 15) & ~(size_t)15) + 16 : 0; }
/* Charge the larger 64-bit host layout on both machines. This keeps eviction
 * decisions reproducible while bounding the smaller RV32 allocations too. */
#define QUAD_ENTRY_BUDGET_BYTES 88u
#define QUAD_CACHE_BUDGET_BYTES (QUAD_BUCKETS * 8u + 8u)
_Static_assert(sizeof(quad_node_entry) <= QUAD_ENTRY_BUDGET_BYTES, "cache node budget");
_Static_assert(sizeof(quad_node_cache) <= QUAD_CACHE_BUDGET_BYTES, "cache table budget");
static void quad_cache_clear(xc_mp_context *c) {
    quad_node_cache *cache = c->quadrature_cache;
    if (!cache)
        return;
    for (unsigned i = 0; i < QUAD_BUCKETS; i++) {
        quad_node_entry *e = cache->buckets[i];
        while (e) {
            quad_node_entry *next = e->next;
            bf_delete(&e->x);
            bf_delete(&e->weight);
            free(e);
            e = next;
        }
    }
    free(cache);
    c->quadrature_cache = 0;
}
/* libbf changes limb lengths frequently. Reuse small blocks within a context
 * instead of calling the target's general allocator at every rounding step.
 * The cache is bounded and is released by xc_mp_end. */
#define MP_ALLOCATION_CLASSES 9u
#define MP_ALLOCATION_CACHE_BYTES (64u * 1024u)
typedef union mp_allocation {
    max_align_t alignment;
    struct {
        union mp_allocation *next;
        size_t capacity, used;
        unsigned bucket;
    } data;
} mp_allocation;
_Static_assert(sizeof(mp_allocation) <= 64, "portable allocation header budget");
/* Charge size-class rounding and our header in addition to the underlying
 * allocator allowance. This is the live quadrature-node budget; the separate
 * free-block pool has its own 64 KiB bound. */
static size_t cache_limb_cost(size_t bytes) {
    if (!bytes)
        return 0;
    size_t capacity = 16;
    while (capacity < bytes && capacity < 4096)
        capacity *= 2;
    if (capacity < bytes)
        capacity = bytes;
    return cache_allocation_cost(capacity + 64);
}
typedef struct {
    mp_allocation *free[MP_ALLOCATION_CLASSES];
    size_t bytes;
} allocation_cache;

static void allocation_release(allocation_cache *cache, mp_allocation *block) {
    if (!block)
        return;
    size_t charge = sizeof(*block) + block->data.capacity;
    if (block->data.bucket < MP_ALLOCATION_CLASSES &&
        charge <= MP_ALLOCATION_CACHE_BYTES - cache->bytes) {
        block->data.next = cache->free[block->data.bucket];
        cache->free[block->data.bucket] = block;
        cache->bytes += charge;
    } else
        free(block);
}
static void *alloc_cb(void *opaque, void *pointer, size_t size) {
    xc_mp_context *context = opaque;
    allocation_cache *cache = context->allocation_cache;
    mp_allocation *old = pointer ? (mp_allocation *)pointer - 1 : NULL;
    if (!cache) {
        if (!size)
            return NULL;
        cache = calloc(1, sizeof(*cache));
        if (!cache)
            return NULL;
        context->allocation_cache = cache;
    }
    if (!size) {
        allocation_release(cache, old);
        return NULL;
    }
    if (old && size <= old->data.capacity) {
        old->data.used = size;
        return pointer;
    }
    unsigned bucket = 0;
    size_t capacity = 16;
    while (capacity < size && bucket < MP_ALLOCATION_CLASSES) {
        capacity *= 2;
        ++bucket;
    }
    if (bucket == MP_ALLOCATION_CLASSES)
        capacity = size;
    if (capacity > SIZE_MAX - sizeof(mp_allocation))
        return NULL;
    mp_allocation *block = bucket < MP_ALLOCATION_CLASSES ? cache->free[bucket] : NULL;
    if (block) {
        cache->free[bucket] = block->data.next;
        cache->bytes -= sizeof(*block) + capacity;
    } else {
        block = malloc(sizeof(*block) + capacity);
        if (!block)
            return NULL;
    }
    block->data.capacity = capacity;
    block->data.used = size;
    block->data.bucket = bucket;
    if (old)
        memcpy(block + 1, pointer, old->data.used);
    allocation_release(cache, old);
    return block + 1;
}
static void allocation_cache_clear(xc_mp_context *context) {
    allocation_cache *cache = context->allocation_cache;
    if (!cache)
        return;
    for (unsigned i = 0; i < MP_ALLOCATION_CLASSES; ++i) {
        mp_allocation *block = cache->free[i];
        while (block) {
            mp_allocation *next = block->data.next;
            free(block);
            block = next;
        }
    }
    free(cache);
    context->allocation_cache = NULL;
}
void xc_mp_init(xc_mp_context *c) {
    c->allocation_cache = NULL;
    c->accuracy = XC_MP_MIXED;
    bf_context_init(&c->bf, alloc_cb, c);
    bf_init(&c->bf, &c->gamma);
    bf_init(&c->bf, &c->gamma_lower);
    bf_init(&c->bf, &c->gamma_upper);
    c->gamma_enclosure_precision = 0;
    c->gamma_precision = 0;
    c->quadrature_calls = 0;
    c->function_evaluations = 0;
    c->quadrature_cache = 0;
    c->gauss_cache = 0;
    c->elementary_cache = 0;
    c->generated_nodes = 0;
    c->reused_nodes = 0;
    c->cache_evictions = 0;
    c->peak_cache_bytes = 0;
    c->status = 0;
    c->last_levels = 0;
}
void xc_mp_end(xc_mp_context *c) {
    xi_elementary_clear(c);
    quad_cache_clear(c);
    xc_gauss_clear(c);
    bf_delete(&c->gamma);
    bf_delete(&c->gamma_lower);
    bf_delete(&c->gamma_upper);
    bf_context_end(&c->bf);
    allocation_cache_clear(c);
}
static void initv(xc_mp_context *c, bf_t *t, unsigned n) {
    for (unsigned i = 0; i < n; i++)
        bf_init(&c->bf, t + i);
}
static void endv(bf_t *t, unsigned n) {
    for (unsigned i = 0; i < n; i++)
        bf_delete(t + i);
}
static int div_ui(bf_t *r, const bf_t *a, uint64_t n, limb_t p) {
    bf_t d;
    bf_init(a->ctx, &d);
    int s = bf_set_ui(&d, n);
    s |= bf_div(r, a, &d, p, R);
    bf_delete(&d);
    return s;
}
static int expm1_core(xc_mp_context *c, bf_t *r, const bf_t *a, limb_t p) {
    bf_t t[4];
    initv(c, t, 4);
    int s = 0;
    if (bf_is_zero(a)) {
        bf_set_zero(r, a->sign);
        endv(t, 4);
        return 0;
    }
    if (a->expn <= -1) {
        s |= bf_set(t, a);
        s |= bf_set(t + 1, a);
        for (uint32_t k = 2; k < 2 * p + 128; k++) {
            s |= bf_mul(t, t, a, p, R);
            s |= div_ui(t, t, k, p);
            s |= bf_add(t + 1, t + 1, t, p, R);
            if (s & BFMASK)
                break;
            if (bf_is_zero(t) || t[0].expn < t[1].expn - (slimb_t)p - 8)
                break;
        }
        s |= bf_set(r, t + 1);
    } else {
        s |= bf_exp(t, a, p, R);
        s |= bf_add_si(r, t, -1, p, R);
    }
    endv(t, 4);
    return s;
}
static int log1p_core(xc_mp_context *c, bf_t *r, const bf_t *a, limb_t p) {
    bf_t t[4];
    initv(c, t, 4);
    int s = 0;
    if (bf_is_zero(a)) {
        bf_set_zero(r, a->sign);
        endv(t, 4);
        return 0;
    }
    if (a->expn <= -1) {
        s |= bf_set(t, a);
        s |= bf_set(t + 1, a);
        for (uint32_t k = 2; k < 2 * p + 128; k++) {
            s |= bf_mul(t, t, a, p, R);
            s |= div_ui(t + 2, t, k, p);
            if (k & 1)
                s |= bf_add(t + 1, t + 1, t + 2, p, R);
            else
                s |= bf_sub(t + 1, t + 1, t + 2, p, R);
            if (s & BFMASK)
                break;
            if (bf_is_zero(t + 2) || t[2].expn < t[1].expn - (slimb_t)p - 8)
                break;
        }
        s |= bf_set(r, t + 1);
    } else {
        s |= bf_add_si(t, a, 1, p, R);
        s |= bf_log(r, t, p, R);
    }
    endv(t, 4);
    return s;
}
int xc_mp_eval(xc_mp_context *c, xc_mp_op op, bf_t *r, const bf_t *a, const bf_t *b, limb_t p) {
    limb_t w = p + 48;
    bf_t t[8];
    initv(c, t, 8);
    int s = 0;
    bf_set_ui(t + 7, 1);
    switch (op) {
    case XCMP_ADD:
        s = bf_add(t, a, b, w, R);
        break;
    case XCMP_SUB:
        s = bf_sub(t, a, b, w, R);
        break;
    case XCMP_MUL:
        s = bf_mul(t, a, b, w, R);
        break;
    case XCMP_DIV:
        s = bf_div(t, a, b, w, R);
        break;
    case XCMP_POW:
        s = bf_pow(t, a, b, w, R);
        break;
    case XCMP_SQRT:
        s = bf_sqrt(t, a, w, R);
        break;
    case XCMP_EXP:
        s = bf_exp(t, a, w, R);
        break;
    case XCMP_LOG:
        s = bf_log(t, a, w, R);
        break;
    case XCMP_SIN:
        s = bf_sin(t, a, w, R);
        break;
    case XCMP_COS:
        s = bf_cos(t, a, w, R);
        break;
    case XCMP_TAN:
        s = bf_tan(t, a, w, R);
        break;
    case XCMP_ASIN:
        s = bf_asin(t, a, w, R);
        break;
    case XCMP_ACOS:
        s = bf_acos(t, a, w, R);
        break;
    case XCMP_ATAN:
        s = bf_atan(t, a, w, R);
        break;
    case XCMP_ATAN2:
        s = bf_atan2(t, a, b, w, R);
        break;
    case XCMP_EXPM1:
        s = expm1_core(c, t, a, w);
        break;
    case XCMP_LOG1P:
        s = log1p_core(c, t, a, w);
        break;
    case XCMP_EXP2:
        s = bf_const_log2(t + 1, w, R);
        s |= bf_mul(t + 2, a, t + 1, w, R);
        s |= bf_exp(t, t + 2, w, R);
        break;
    case XCMP_LOG2:
    case XCMP_LOG10:
        s = bf_log(t + 1, a, w, R);
        if (op == XCMP_LOG2)
            s |= bf_const_log2(t + 2, w, R);
        else {
            bf_set_ui(t + 3, 10);
            s |= bf_log(t + 2, t + 3, w, R);
        }
        s |= bf_div(t, t + 1, t + 2, w, R);
        break;
    case XCMP_SINH:
        s = bf_set(t + 6, a);
        t[6].sign = 0;
        s |= expm1_core(c, t + 1, t + 6, w);
        s |= bf_add_si(t + 2, t + 1, 1, w, R);
        s |= bf_div(t + 3, t + 1, t + 2, w, R);
        s |= bf_add(t, t + 1, t + 3, w, R);
        s |= bf_mul_2exp(t, -1, w, R);
        t[0].sign = a->sign;
        break;
    case XCMP_COSH:
        s = bf_exp(t + 1, a, w, R);
        s |= bf_div(t + 2, t + 7, t + 1, w, R);
        s |= bf_add(t, t + 1, t + 2, w, R);
        s |= bf_mul_2exp(t, -1, w, R);
        break;
    case XCMP_TANH:
        s = bf_set(t + 2, a);
        t[2].sign = 1;
        s |= bf_mul_2exp(t + 2, 1, w, R);
        s |= expm1_core(c, t + 1, t + 2, w);
        s |= bf_add_si(t + 2, t + 1, 2, w, R);
        s |= bf_div(t, t + 1, t + 2, w, R);
        t[0].sign = a->sign;
        break;
    case XCMP_ASINH:
        s = bf_set(t + 1, a);
        t[1].sign = 0;
        s |= bf_mul(t + 2, t + 1, t + 1, w, R);
        s |= bf_add_si(t + 3, t + 2, 1, w, R);
        s |= bf_sqrt(t + 4, t + 3, w, R);
        s |= bf_add_si(t + 4, t + 4, 1, w, R);
        s |= bf_div(t + 5, t + 2, t + 4, w, R);
        s |= bf_add(t + 5, t + 5, t + 1, w, R);
        s |= log1p_core(c, t, t + 5, w);
        t[0].sign = a->sign;
        break;
    case XCMP_ACOSH:
        s = bf_add_si(t + 1, a, -1, w, R);
        s |= bf_add_si(t + 2, a, 1, w, R);
        s |= bf_mul(t + 3, t + 1, t + 2, w, R);
        s |= bf_sqrt(t + 4, t + 3, w, R);
        s |= bf_add(t + 5, t + 1, t + 4, w, R);
        s |= log1p_core(c, t, t + 5, w);
        break;
    case XCMP_ATANH:
        s = bf_set(t + 1, a);
        t[1].sign = 0;
        s |= bf_sub(t + 2, t + 7, t + 1, w, R);
        s |= bf_mul_ui(t + 3, t + 1, 2, w, R);
        s |= bf_div(t + 4, t + 3, t + 2, w, R);
        s |= log1p_core(c, t, t + 4, w);
        s |= bf_mul_2exp(t, -1, w, R);
        t[0].sign = a->sign;
        break;
    case XCMP_SEC:
    case XCMP_CSC:
    case XCMP_COT:
    case XCMP_SECH:
    case XCMP_CSCH:
    case XCMP_COTH: {
        xc_mp_op f = op == XCMP_SEC    ? XCMP_COS
                     : op == XCMP_CSC  ? XCMP_SIN
                     : op == XCMP_COT  ? XCMP_TAN
                     : op == XCMP_SECH ? XCMP_COSH
                     : op == XCMP_CSCH ? XCMP_SINH
                                       : XCMP_TANH;
        s = xc_mp_eval(c, f, t + 1, a, 0, w);
        s |= bf_div(t, t + 7, t + 1, w, R);
        break;
    }
    case XCMP_ASEC:
    case XCMP_ACSC:
        s = bf_set(t + 1, a);
        t[1].sign = 0;
        s |= bf_add_si(t + 2, t + 1, -1, w, R);
        s |= bf_add_si(t + 3, t + 1, 1, w, R);
        s |= bf_mul(t + 4, t + 2, t + 3, w, R);
        s |= bf_sqrt(t + 5, t + 4, w, R);
        if (op == XCMP_ASEC) {
            t[7].sign = a->sign;
            s |= bf_atan2(t, t + 5, t + 7, w, R);
        } else {
            s |= bf_atan2(t, t + 7, t + 5, w, R);
            t[0].sign = a->sign;
        }
        break;
    case XCMP_ACOT:
        s = bf_atan2(t, t + 7, a, w, R);
        break;
    case XCMP_ASECH:
        s = bf_sub(t + 1, t + 7, a, w, R);
        s |= bf_add(t + 2, t + 7, a, w, R);
        s |= bf_mul(t + 3, t + 1, t + 2, w, R);
        s |= bf_sqrt(t + 4, t + 3, w, R);
        s |= bf_add(t + 5, t + 1, t + 4, w, R);
        s |= bf_div(t + 6, t + 5, a, w, R);
        s |= log1p_core(c, t, t + 6, w);
        break;
    case XCMP_ACSCH:
        s = bf_div(t + 1, t + 7, a, w, R);
        s |= xc_mp_eval(c, XCMP_ASINH, t, t + 1, 0, w);
        break;
    case XCMP_ACOTH:
        s = bf_set(t + 1, a);
        t[1].sign = 0;
        s |= bf_add_si(t + 2, t + 1, -1, w, R);
        s |= bf_mul_ui(t + 3, t + 7, 2, w, R);
        s |= bf_div(t + 4, t + 3, t + 2, w, R);
        s |= log1p_core(c, t, t + 4, w);
        s |= bf_mul_2exp(t, -1, w, R);
        t[0].sign = a->sign;
        break;
    default:
        bf_set_nan(t);
        s = BF_ST_INVALID_OP;
    }
    s |= bf_set(r, t);
    s |= bf_round(r, p, R);
    endv(t, 8);
    c->status |= (unsigned)s;
    return s;
}
int xc_mp_rootn(xc_mp_context *c, bf_t *r, const bf_t *a, int32_t n, limb_t p) {
    if (!n || (a->sign && !(n & 1) && !bf_is_zero(a))) {
        bf_set_nan(r);
        return BF_ST_INVALID_OP;
    }
    bf_t t[4];
    initv(c, t, 4);
    bf_set(t, a);
    t[0].sign = 0;
    bf_set_si(t + 1, n);
    bf_set_ui(t + 2, 1);
    int s = bf_div(t + 3, t + 2, t + 1, p + 64, R);
    s |= bf_pow(t + 2, t, t + 3, p + 48, R);
    t[2].sign = a->sign;
    s |= bf_set(r, t + 2);
    s |= bf_round(r, p, R);
    endv(t, 4);
    c->status |= (unsigned)s;
    return s;
}
int xc_mp_gamma(xc_mp_context *c, bf_t *r, limb_t p) {
    if (c->gamma_precision >= p) {
        int s = bf_set(r, &c->gamma);
        s |= bf_round(r, p, R);
        return s;
    }
    limb_t w = p + 64;
    uint32_t n = (uint32_t)((p + 96) / 4);
    if (n < 16)
        n = 16;
    bf_t t[9];
    initv(c, t, 9);
    bf_set_ui(t, 1);
    bf_set_ui(t + 1, 1);
    bf_set_zero(t + 2, 0);
    bf_set_zero(t + 3, 0);
    int s = 0;
    /* I=sum n^(2k)/(k!)^2; S=sum H_k*n^(2k)/(k!)^2. */
    for (uint32_t k = 1; k < 8 * n + w + 64; k++) {
        s |= bf_mul_ui(t, t, (uint64_t)n * n, w, R);
        s |= div_ui(t, t, (uint64_t)k * k, w);
        s |= bf_set_ui(t + 4, 1);
        s |= div_ui(t + 4, t + 4, k, w);
        s |= bf_add(t + 2, t + 2, t + 4, w, R);
        s |= bf_add(t + 1, t + 1, t, w, R);
        s |= bf_mul(t + 4, t, t + 2, w, R);
        s |= bf_add(t + 3, t + 3, t + 4, w, R);
        if (s & BFMASK)
            break;
        if (k > 2 * n && (bf_is_zero(t) || t[0].expn < t[1].expn - (slimb_t)w - 16))
            break;
    }
    s |= bf_div(t + 5, t + 3, t + 1, w, R);
    bf_set_ui(t + 6, n);
    s |= bf_log(t + 7, t + 6, w, R);
    s |= bf_sub(t + 8, t + 5, t + 7, w, R);
    s |= bf_set(&c->gamma, t + 8);
    s |= bf_round(&c->gamma, p + 16, R);
    if (!(s & BFMASK) && bf_is_finite(&c->gamma))
        c->gamma_precision = p + 16;
    else
        c->gamma_precision = 0;
    s |= bf_set(r, &c->gamma);
    s |= bf_round(r, p, R);
    endv(t, 9);
    c->status |= (unsigned)s;
    return s;
}
/* Normalized nodes depend only on working precision and the dyadic mesh.
 * Cache both values before applying any interval or callback-specific data. */
static int quad_node_compute(xc_mp_context *c, bf_t *x, bf_t *weight, const bf_t *pi_half,
                             uint32_t k, unsigned level, limb_t w) {
    bf_t t[10];
    initv(c, t, 10);
    int s = bf_set_ui(t, k);
    c->generated_nodes++;
    s |= bf_mul_2exp(t, -(slimb_t)level, w, R);
    s |= bf_exp(t + 1, t, w, R);
    bf_set_ui(t + 9, 1);
    s |= bf_div(t + 2, t + 9, t + 1, w, R);
    s |= bf_sub(t + 3, t + 1, t + 2, w, R);
    s |= bf_mul_2exp(t + 3, -1, w, R);
    s |= bf_add(t + 4, t + 1, t + 2, w, R);
    s |= bf_mul_2exp(t + 4, -1, w, R);
    s |= bf_mul(t + 5, pi_half, t + 3, w, R);
    s |= bf_mul_2exp(t + 5, 1, w, R);
    bf_neg(t + 5);
    s |= bf_exp(t + 6, t + 5, w, R);
    s |= bf_add(t + 7, t + 9, t + 6, w, R);
    s |= bf_mul_ui(x, t + 6, 2, w, R);
    s |= bf_div(x, x, t + 7, w, R);
    s |= bf_mul(weight, pi_half, t + 4, w, R);
    s |= bf_mul(weight, weight, t + 6, w, R);
    s |= bf_mul_2exp(weight, 2, w, R);
    s |= bf_mul(t + 8, t + 7, t + 7, w, R);
    s |= bf_div(weight, weight, t + 8, w, R);
    endv(t, 10);
    return s;
}
static int quad_node(xc_mp_context *c, bf_t *x, bf_t *weight, const bf_t *pi_half, uint32_t k,
                     unsigned level, limb_t w) {
#if XC_MP_CACHE_NODES
    unsigned bucket =
        ((uint32_t)w * 2654435761u + k * 2246822519u + level * 3266489917u) & (QUAD_BUCKETS - 1);
    quad_node_cache *cache = c->quadrature_cache;
    if (cache)
        for (quad_node_entry *e = cache->buckets[bucket]; e; e = e->next)
            if (e->precision == w && e->k == k && e->level == level) {
                c->reused_nodes++;
                return e->status | bf_set(x, &e->x) | bf_set(weight, &e->weight);
            }
#endif
    int s = quad_node_compute(c, x, weight, pi_half, k, level, w);
#if XC_MP_CACHE_NODES
    if (s & BFMASK)
        return s;
    size_t need = cache_allocation_cost(QUAD_ENTRY_BUDGET_BYTES) +
                  cache_limb_cost(x->len * sizeof(limb_t)) +
                  cache_limb_cost(weight->len * sizeof(limb_t));
    if (need + cache_allocation_cost(QUAD_CACHE_BUDGET_BYTES) > XC_MP_CACHE_MAX_BYTES)
        return s;
    if (cache && cache->bytes + need > XC_MP_CACHE_MAX_BYTES) {
        quad_cache_clear(c);
        c->cache_evictions++;
        cache = 0;
    }
    if (!cache) {
        cache = malloc(sizeof(*cache));
        if (!cache)
            return s;
        memset(cache, 0, sizeof(*cache));
        cache->bytes = cache_allocation_cost(QUAD_CACHE_BUDGET_BYTES);
        c->quadrature_cache = cache;
    }
    quad_node_entry *e = malloc(sizeof(*e));
    if (!e)
        return s;
    bf_init(&c->bf, &e->x);
    bf_init(&c->bf, &e->weight);
    int copied = bf_set(&e->x, x) | bf_set(&e->weight, weight);
    if (copied & BF_ST_MEM_ERROR) {
        bf_delete(&e->x);
        bf_delete(&e->weight);
        free(e);
        return s;
    }
    e->precision = w;
    e->k = k;
    e->level = level;
    e->status = s;
    e->next = cache->buckets[bucket];
    cache->buckets[bucket] = e;
    cache->bytes += need;
    if (cache->bytes > c->peak_cache_bytes)
        c->peak_cache_bytes = cache->bytes;
#endif
    return s;
}
static int tiny_contribution(const bf_t *x, slimb_t threshold) {
    return bf_is_zero(x) || x->expn < threshold;
}
int xc_mp_integrate(xc_mp_context *c, bf_t *r, xc_mp_callback fn, void *arg, const bf_t *a,
                    const bf_t *b, limb_t p) {
    c->quadrature_calls++;
    bf_t t[23];
    initv(c, t, 23);
    int s = 0;
    unsigned level = 0;
    /* The normalized cache stores 1-tanh(u)=2 exp(-2u)/(1+exp(-2u)).
     * Endpoint distances therefore remain representable when tanh(u) rounds
     * to one. An unresolved singular endpoint raises working precision. */
    for (unsigned attempt = 0; attempt < 4; attempt++) {
        limb_t w = (p + 48) << attempt;
        s |= bf_add(t, a, b, w, R);
        s |= bf_mul_2exp(t, -1, w, R);
        s |= bf_sub(t + 1, b, a, w, R);
        s |= bf_mul_2exp(t + 1, -1, w, R);
        s |= bf_const_pi(t + 2, w, R);
        s |= bf_mul_2exp(t + 2, -1, w, R);
        bf_set_zero(t + 4, 0);
        bf_set_zero(t + 20, 0);
        if (bf_is_zero(t + 1)) {
            bf_set_zero(r, 0);
            endv(t, 23);
            return 0;
        }
        int need_precision = 0;
        for (level = 0; level < 12; level++) {
            bf_set_ui(t + 3, 1);
            s |= bf_mul_2exp(t + 3, -(slimb_t)level, w, R);
            bf_set_zero(t + 5, 0);
            int endpoint_limited = 0, tail_small = 0;
            uint32_t start = level ? 1 : 0, step = level ? 2 : 1;
            for (uint32_t k = start; k < (1u << (level + 8)); k += step) {
                s |= quad_node(c, t + 14, t + 15, t + 2, k, level, w);
                s |= bf_mul(t + 15, t + 15, t + 1, w, R);
                s |= bf_mul(t + 19, t + 1, t + 14, w, R);
                s |= bf_sub(t + 16, b, t + 19, w, R);
                unsigned saved = c->status;
                c->function_evaluations++;
                int fs = fn(c, t + 17, t + 16, w, arg);
                if ((fs & BFMASK) || !bf_is_finite(t + 17)) {
                    if (bf_cmp(t + 16, a) == 0 || bf_cmp(t + 16, b) == 0) {
                        c->status = saved;
                        endpoint_limited = 1;
                        break;
                    }
                    s |= fs | BF_ST_INVALID_OP;
                    bf_set_nan(t + 20);
                    goto done;
                }
                s |= fs;
                s |= bf_mul(t + 18, t + 17, t + 15, w, R);
                if (k) {
                    s |= bf_add(t + 16, a, t + 19, w, R);
                    saved = c->status;
                    c->function_evaluations++;
                    fs = fn(c, t + 17, t + 16, w, arg);
                    if ((fs & BFMASK) || !bf_is_finite(t + 17)) {
                        if (bf_cmp(t + 16, a) == 0 || bf_cmp(t + 16, b) == 0) {
                            c->status = saved;
                            endpoint_limited = 1;
                            break;
                        }
                        s |= fs | BF_ST_INVALID_OP;
                        bf_set_nan(t + 20);
                        goto done;
                    }
                    s |= fs;
                    s |= bf_mul(t + 8, t + 17, t + 15, w, R);
                }
                s |= bf_add(t + 5, t + 5, t + 18, w, R);
                if (k)
                    s |= bf_add(t + 5, t + 5, t + 8, w, R);
                slimb_t scale = t[5].expn > 0 ? t[5].expn : 0;
                if (k && tiny_contribution(t + 18, scale - (slimb_t)p - 24) &&
                    tiny_contribution(t + 8, scale - (slimb_t)p - 24)) {
                    tail_small = 1;
                    break;
                }
                if (s & BFMASK)
                    goto done;
            }
            s |= bf_mul(t + 20, t + 5, t + 3, w, R);
            if (level) {
                s |= bf_mul_2exp(t + 4, -1, w, R);
                s |= bf_add(t + 20, t + 20, t + 4, w, R);
                s |= bf_mul_2exp(t + 4, 1, w, R);
                s |= bf_sub(t + 21, t + 20, t + 4, w, R);
                slimb_t scale = t[20].expn > 0 ? t[20].expn : 0;
                if (tail_small && (bf_is_zero(t + 21) || t[21].expn < scale - (slimb_t)p - 4))
                    goto done;
            }
            s |= bf_set(t + 4, t + 20);
            if (endpoint_limited && level >= 6) {
                need_precision = 1;
                break;
            }
        }
        if (!need_precision)
            break;
    }
    s |= XC_MP_NO_CONVERGENCE;
done:
    c->last_levels = level + 1;
    s |= bf_set(r, t + 20);
    s |= bf_round(r, p, R);
    endv(t, 23);
    c->status |= (unsigned)s;
    return s;
}
static int exprel_callback(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p, void *arg) {
    (void)arg;
    if (bf_is_zero(x))
        return bf_set_ui(r, 1);
    bf_t e;
    bf_init(&c->bf, &e);
    int s = expm1_core(c, &e, x, p + 48);
    s |= bf_div(r, &e, x, p, R);
    bf_delete(&e);
    return s;
}
static int li_e1_callback(xc_mp_context *c, bf_t *r, const bf_t *u, limb_t p, void *arg) {
    const bf_t *logx = arg;
    bf_t t[3];
    initv(c, t, 3);
    int s = bf_set(t, u);
    bf_neg(t);
    s |= bf_exp(t + 1, t, p + 32, R);
    s |= bf_sub(t + 2, u, logx, p + 32, R);
    s |= bf_div(r, t + 1, t + 2, p, R);
    endv(t, 3);
    return s;
}
int xc_mp_li(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p) {
    bf_t t[7];
    initv(c, t, 7);
    limb_t w = p + 32;
    int s = 0;
    bf_set_ui(t + 6, 1);
    if (x->sign && !bf_is_zero(x)) {
        bf_set_nan(r);
        endv(t, 7);
        return BF_ST_INVALID_OP;
    }
    if (bf_is_zero(x)) {
        bf_set_zero(r, 1);
        endv(t, 7);
        return 0;
    }
    s |= bf_log(t, x, w, R);
    bf_neg(t + 6);
    if (bf_cmp(t, t + 6) < 0) {
        bf_set_zero(t + 3, 0);
        s |= xc_mp_integrate_infinite(c, t + 4, li_e1_callback, t, t + 3, 1, w + 32);
        s |= bf_mul(r, x, t + 4, w, R);
        bf_neg(r);
        s |= bf_round(r, p, R);
        endv(t, 7);
        c->status |= (unsigned)s;
        return s;
    }
    s |= bf_set(t + 1, t);
    t[1].sign = 0;
    s |= bf_log(t + 2, t + 1, w, R);
    bf_set_zero(t + 3, 0);
    /* li(x) = gamma + log|log(x)| + integral_0^log(x) exprel(t) dt. */
    s |= xc_mp_integrate(c, t + 4, exprel_callback, 0, t + 3, t, w);
    s |= xc_mp_gamma(c, t + 5, w);
    s |= bf_add(t + 4, t + 4, t + 5, w, R);
    s |= bf_add(r, t + 4, t + 2, w, R);
    s |= bf_round(r, p, R);
    endv(t, 7);
    c->status |= (unsigned)s;
    return s;
}
int xc_mp_root(xc_mp_context *c, bf_t *r, xc_mp_callback fn, xc_mp_callback derivative, void *arg,
               const bf_t *lo, const bf_t *hi, limb_t p, unsigned *iterations) {
    bf_t t[11];
    initv(c, t, 11);
    int s = 0;
    unsigned i = 0, limit = 2 * p + 128;
    if (iterations)
        *iterations = 0;
    if (bf_cmp(lo, hi) >= 0) {
        bf_set_nan(r);
        endv(t, 11);
        return BF_ST_INVALID_OP;
    }
    s |= bf_set(t + 1, lo);
    s |= bf_set(t + 2, hi);
    s |= fn(c, t + 8, lo, p + 64, arg);
    s |= fn(c, t + 9, hi, p + 64, arg);
    if ((s & BFMASK) || bf_is_nan(t + 8) || bf_is_nan(t + 9)) {
        s |= BF_ST_INVALID_OP;
        bf_set_nan(t);
        goto finish;
    }
    if (bf_is_zero(t + 8)) {
        s |= bf_set(t, lo);
        goto finish;
    }
    if (bf_is_zero(t + 9)) {
        s |= bf_set(t, hi);
        goto finish;
    }
    if (t[8].sign == t[9].sign) {
        s |= BF_ST_INVALID_OP;
        bf_set_nan(t);
        goto finish;
    }
    s |= bf_add(t, lo, hi, p + 64, R);
    s |= bf_mul_2exp(t, -1, p + 64, R);
    for (i = 0; i < limit; i++) {
        limb_t w = i >= 16 ? p + 64 : ((limb_t)32 << (i / 2));
        if (w > p + 64)
            w = p + 64;
        s |= fn(c, t + 3, t, w, arg);
        if (s & BFMASK)
            break;
        if (bf_is_zero(t + 3)) {
            if (w >= p + 64)
                break;
            continue;
        }
        if (t[3].sign == t[8].sign) {
            s |= bf_set(t + 1, t);
            s |= bf_set(t + 8, t + 3);
        } else {
            s |= bf_set(t + 2, t);
            s |= bf_set(t + 9, t + 3);
        }
        int use_newton = 0;
        if (derivative) {
            s |= derivative(c, t + 4, t, w, arg);
            if (s & BFMASK)
                break;
            use_newton = !bf_is_zero(t + 4) && bf_is_finite(t + 4);
        }
        if (use_newton) {
            s |= bf_div(t + 5, t + 3, t + 4, w, R);
            s |= bf_sub(t + 6, t, t + 5, w, R);
            /* Keep an iterate that stalls only because the current stage is rounded;
             * the next stage increases precision instead of discarding earned digits. */
            if (bf_cmp(t + 6, t) != 0 && (bf_cmp(t + 6, t + 1) <= 0 || bf_cmp(t + 6, t + 2) >= 0))
                use_newton = 0;
        }
        if (!use_newton) {
            s |= bf_add(t + 6, t + 1, t + 2, w, R);
            s |= bf_mul_2exp(t + 6, -1, w, R);
        }
        s |= bf_sub(t + 7, t + 6, t, w, R);
        s |= bf_set(t, t + 6);
        if (s & BFMASK)
            break;
        slimb_t scale = bf_is_zero(t) ? 0 : t[0].expn;
        if (w >= p + 64 && (bf_is_zero(t + 7) || t[7].expn < scale - (slimb_t)p - 16))
            break;
    }
    if (i == limit)
        s |= XC_MP_NO_CONVERGENCE;
    if (iterations)
        *iterations = i < limit ? i + 1 : i;
finish:
    s |= bf_set(r, t);
    s |= bf_round(r, p, R);
    endv(t, 11);
    c->status |= (unsigned)s;
    return s;
}
static int li_callback(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p, void *arg) {
    (void)arg;
    return xc_mp_li(c, r, x, p);
}
static int li_derivative(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p, void *arg) {
    (void)arg;
    bf_t t[2];
    initv(c, t, 2);
    int s = bf_log(t, x, p + 32, R);
    s |= bf_set_ui(t + 1, 1);
    s |= bf_div(r, t + 1, t, p, R);
    endv(t, 2);
    return s;
}
int xc_mp_li_root(xc_mp_context *c, bf_t *r, limb_t p, unsigned *iterations) {
    bf_t a, b;
    bf_init(&c->bf, &a);
    bf_init(&c->bf, &b);
    bf_set_ui(&a, 11);
    div_ui(&a, &a, 10, p + 64);
    bf_set_ui(&b, 2);
    int s = xc_mp_root(c, r, li_callback, li_derivative, 0, &a, &b, p, iterations);
    bf_delete(&a);
    bf_delete(&b);
    return s;
}

typedef struct {
    xc_mp_callback fn, regularized;
    void *arg;
    const bf_t *anchor;
    const bf_t *pole;
    bf_t fc;
    int direction;
} transform_data;
static int infinite_callback(xc_mp_context *c, bf_t *r, const bf_t *u, limb_t p, void *opaque) {
    transform_data *d = opaque;
    bf_t t[8];
    initv(c, t, 8);
    int s = 0;
    limb_t w = p + 48;
    bf_set_ui(t, 1);
    if (d->direction == 0) {
        s |= bf_sub(t + 1, t, u, w, R);
        s |= bf_add(t + 2, t, u, w, R);
        s |= bf_mul(t + 3, t + 1, t + 2, w, R);
        s |= bf_div(t + 4, u, t + 3, w, R);
        s |= bf_mul(t + 5, u, u, w, R);
        s |= bf_add_si(t + 5, t + 5, 1, w, R);
        s |= bf_mul(t + 6, t + 3, t + 3, w, R);
        s |= bf_div(t + 7, t + 5, t + 6, w, R);
    } else {
        s |= bf_sub(t + 3, t, u, w, R);
        s |= bf_div(t + 4, u, t + 3, w, R);
        if (d->direction < 0)
            bf_neg(t + 4);
        s |= bf_add(t + 4, t + 4, d->anchor, w, R);
        s |= bf_mul(t + 6, t + 3, t + 3, w, R);
        s |= bf_div(t + 7, t, t + 6, w, R);
    }
    if (!(s & BFMASK)) {
        s |= d->fn(c, t + 1, t + 4, w, d->arg);
        s |= bf_mul(r, t + 1, t + 7, p, R);
    } else
        bf_set_nan(r);
    endv(t, 8);
    return s;
}
int xc_mp_integrate_infinite(xc_mp_context *c, bf_t *r, xc_mp_callback fn, void *arg,
                             const bf_t *anchor, int direction, limb_t p) {
    if (direction < -1 || direction > 1) {
        bf_set_nan(r);
        return BF_ST_INVALID_OP;
    }
    if (direction == 0) {
        bf_t t[3];
        initv(c, t, 3);
        bf_set_zero(t, 0);
        int s = xc_mp_integrate_infinite(c, t + 1, fn, arg, t, -1, p + 32);
        if (!(s & (BFMASK | XC_MP_NO_CONVERGENCE)))
            s |= xc_mp_integrate_infinite(c, t + 2, fn, arg, t, 1, p + 32);
        if (s & (BFMASK | XC_MP_NO_CONVERGENCE))
            bf_set_nan(r);
        else
            s |= bf_add(r, t + 1, t + 2, p, R);
        endv(t, 3);
        c->status |= (unsigned)s;
        return s;
    }
    bf_t a, b;
    bf_init(&c->bf, &a);
    bf_init(&c->bf, &b);
    bf_set_si(&a, direction ? 0 : -1);
    bf_set_ui(&b, 1);
    transform_data d = {0};
    d.fn = fn;
    d.arg = arg;
    d.anchor = anchor;
    d.direction = direction;
    int s = xc_mp_integrate(c, r, infinite_callback, &d, &a, &b, p);
    bf_delete(&a);
    bf_delete(&b);
    return s;
}
static int pv_callback(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p, void *opaque) {
    transform_data *d = opaque;
    if (d->regularized)
        return d->regularized(c, r, x, p, d->arg);
    bf_t t[6];
    initv(c, t, 6);
    limb_t w = p + 48;
    int s = bf_sub(t, x, d->pole, w, R);
    if (!bf_is_zero(t)) {
        s |= d->fn(c, t + 1, x, w, d->arg);
        s |= bf_sub(t + 2, t + 1, &d->fc, w, R);
        s |= bf_div(r, t + 2, t, p, R);
    } else {
        /* Continuous limit from a symmetric derivative, with guard precision.
         * A caller-supplied regularized callback can use exact AD instead. */
        bf_set_ui(t + 1, 1);
        s |= bf_mul_2exp(t + 1, -(slimb_t)(p + 32) / 2, w, R);
        s |= bf_add(t + 2, x, t + 1, w, R);
        s |= bf_sub(t + 3, x, t + 1, w, R);
        s |= d->fn(c, t + 4, t + 2, 2 * w, d->arg);
        s |= d->fn(c, t + 5, t + 3, 2 * w, d->arg);
        s |= bf_sub(t + 4, t + 4, t + 5, 2 * w, R);
        s |= bf_mul_2exp(t + 1, 1, w, R);
        s |= bf_div(r, t + 4, t + 1, p, R);
    }
    endv(t, 6);
    return s;
}
int xc_mp_integrate_pv(xc_mp_context *c, bf_t *r, xc_mp_callback fn, xc_mp_callback stable_quotient,
                       void *arg, const bf_t *a, const bf_t *b, const bf_t *pole, limb_t p) {
    if (bf_cmp(a, pole) >= 0 || bf_cmp(pole, b) >= 0) {
        bf_set_nan(r);
        return BF_ST_INVALID_OP;
    }
    transform_data d = {0};
    d.fn = fn;
    d.regularized = stable_quotient;
    d.arg = arg;
    d.pole = pole;
    bf_init(&c->bf, &d.fc);
    limb_t w = p + 48;
    bf_t t[6];
    initv(c, t, 6);
    int s = fn(c, &d.fc, pole, w, arg);
    s |= xc_mp_integrate(c, t, pv_callback, &d, a, b, w);
    s |= bf_sub(t + 1, b, pole, w, R);
    s |= bf_sub(t + 2, a, pole, w, R);
    t[2].sign = 0;
    s |= bf_div(t + 3, t + 1, t + 2, w, R);
    s |= bf_log(t + 4, t + 3, w, R);
    s |= bf_mul(t + 5, &d.fc, t + 4, w, R);
    s |= bf_add(r, t, t + 5, p, R);
    bf_delete(&d.fc);
    endv(t, 6);
    c->status |= (unsigned)s;
    return s;
}

static int infinity_pair_callback(xc_mp_context *c, bf_t *r, const bf_t *x, limb_t p,
                                  void *opaque) {
    transform_data *d = opaque;
    bf_t t[3];
    initv(c, t, 3);
    int s = bf_set(t, x);
    bf_neg(t);
    s |= d->fn(c, t + 1, x, p + 32, d->arg);
    s |= d->fn(c, t + 2, t, p + 32, d->arg);
    s |= bf_add(r, t + 1, t + 2, p, R);
    endv(t, 3);
    return s;
}
int xc_mp_integrate_infinity_pv(xc_mp_context *c, bf_t *r, xc_mp_callback fn, void *arg, limb_t p) {
    bf_t zero;
    bf_init(&c->bf, &zero);
    bf_set_zero(&zero, 0);
    transform_data d = {0};
    d.fn = fn;
    d.arg = arg;
    int s = xc_mp_integrate_infinite(c, r, infinity_pair_callback, &d, &zero, 1, p);
    bf_delete(&zero);
    return s;
}
int xc_mp_integrate_laurent_pv(xc_mp_context *c, bf_t *r, xc_mp_callback regular, void *arg,
                               const bf_t *a, const bf_t *b, const xc_mp_laurent_term *terms,
                               size_t count, limb_t p) {
    if (bf_cmp(a, b) >= 0) {
        bf_set_nan(r);
        return BF_ST_INVALID_OP;
    }
    bf_t t[8];
    initv(c, t, 8);
    limb_t w = p + 48;
    int s = 0;
    bf_set_zero(t, 0);
    for (size_t i = 0; i < count; i++) {
        const bf_t *pole = terms[i].pole, *coefficient = terms[i].coefficient;
        unsigned order = terms[i].order;
        if (bf_is_zero(coefficient))
            continue;
        int inside = bf_cmp(a, pole) < 0 && bf_cmp(pole, b) < 0;
        if (!order || bf_cmp(a, pole) == 0 || bf_cmp(b, pole) == 0 ||
            (inside && order >= 2 && !(order & 1))) {
            s |= BF_ST_INVALID_OP;
            bf_set_nan(t);
            goto finish_laurent;
        }
        s |= bf_sub(t + 1, b, pole, w, R);
        s |= bf_sub(t + 2, a, pole, w, R);
        if (order == 1) {
            t[1].sign = 0;
            t[2].sign = 0;
            s |= bf_div(t + 3, t + 1, t + 2, w, R);
            s |= bf_log(t + 4, t + 3, w, R);
        } else {
            s |= bf_set_si(t + 5, 1 - (int64_t)order);
            s |= bf_pow(t + 3, t + 1, t + 5, w, R);
            s |= bf_pow(t + 4, t + 2, t + 5, w, R);
            s |= bf_sub(t + 4, t + 3, t + 4, w, R);
            s |= bf_div(t + 4, t + 4, t + 5, w, R);
        }
        s |= bf_mul(t + 6, t + 4, coefficient, w, R);
        s |= bf_add(t, t, t + 6, w, R);
    }
    if (regular) {
        s |= xc_mp_integrate(c, t + 7, regular, arg, a, b, w);
        s |= bf_add(t, t, t + 7, w, R);
    }
finish_laurent:
    s |= bf_set(r, t);
    s |= bf_round(r, p, R);
    endv(t, 8);
    c->status |= (unsigned)s;
    return s;
}
