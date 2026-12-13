/* SPDX-License-Identifier: MIT
 * Taylor's theorem bounds each panel using an interval coefficient on the
 * entire panel. Increasing sampling density alone is never used as a proof.
 */
#include "xc_interval_internal.h"
#include "xc_gauss_internal.h"
#include "xc_expression.h"
#include <stdlib.h>
#include <string.h>

typedef struct {
    xi domain, integral;
    bf_t width, rounding_width, estimate;
    int valid, uses_budget;
} panel;
static void panel_init(panel *r, xc_mp_context *context) {
    xc_mp_interval_init(context, &r->domain);
    xc_mp_interval_init(context, &r->integral);
    bf_init(&context->bf, &r->width);
    bf_init(&context->bf, &r->rounding_width);
    bf_init(&context->bf, &r->estimate);
    r->valid = 0;
    r->uses_budget = 0;
}

static int exact_midpoint(bf_t *mid, const xi *x) {
    int s = bf_add(mid, &x->lower, &x->upper, BF_PREC_INF, BF_RNDN);
    s |= bf_mul_2exp(mid, -1, BF_PREC_INF, BF_RNDN);
    return s;
}
int xi_narrow_enough(const xi *value, limb_t requested, xi_precision p) {
    if (p.context->accuracy >= XC_MP_RELATIVE && xi_zero_in(value) &&
        bf_cmp(&value->lower, &value->upper) != 0)
        return 0;
    bf_t width, scale, tolerance;
    bf_init(&p.context->bf, &width);
    bf_init(&p.context->bf, &scale);
    bf_init(&p.context->bf, &tolerance);
    int s = xi_width(&width, value, p) | bf_set_ui(&scale, 1);
    if (p.context->accuracy != XC_MP_ABSOLUTE && !xi_zero_in(value)) {
        const bf_t *near =
            bf_cmpu(&value->lower, &value->upper) < 0 ? &value->lower : &value->upper;
        if (p.context->accuracy == XC_MP_RELATIVE || bf_cmpu(near, &scale) < 0) {
            s |= bf_set(&scale, near);
            scale.sign = 0;
        }
    }
    s |= bf_set(&tolerance, &scale);
    s |= bf_mul_2exp(&tolerance, -(slimb_t)requested, p.bits, BF_RNDD);
    int done = !(s & ~BF_ST_INEXACT) && bf_cmp(&width, &tolerance) <= 0;
    bf_delete(&width);
    bf_delete(&scale);
    bf_delete(&tolerance);
    return done;
}
int xc_enclosure_meets_accuracy(xc_mp_context *context, const xi *value, limb_t bits) {
    if (!context || !value || !xi_valid(value) || bits < 2 || bits > BF_PREC_MAX / 4)
        return 0;
    limb_t precision =
        (value->lower.len > value->upper.len ? value->lower.len : value->upper.len) * LIMB_BITS +
        64;
    if (precision < bits + 64)
        precision = bits + 64;
    return xi_narrow_enough(value, bits, (xi_precision){context, precision});
}
static xi *coefficients_new(xc_mp_context *c, unsigned n) {
    xi *v = malloc(((size_t)n + 1) * sizeof(*v));
    if (v)
        for (unsigned i = 0; i <= n; ++i)
            xc_mp_interval_init(c, v + i);
    return v;
}
static void coefficients_free(xi *v, unsigned n) {
    if (!v)
        return;
    for (unsigned i = 0; i <= n; ++i)
        xc_mp_interval_clear(v + i);
    free(v);
}
/* Disjoint endpoint images give a lower bound on the image's diameter.
 * If that diameter already exceeds the requested width, more arithmetic
 * precision cannot repair this input interval. A decimal-owning caller can
 * reparse its input; a caller-owned uncertain interval must remain uncertain. */
static int input_width_exceeds_goal(xc_mp_context *context, xc_taylor_function f, void *arg,
                                    const xi *x, unsigned order, limb_t bits, xi *coefficients,
                                    xi_precision p, xc_enclosure_work *work) {
    if (!bf_cmp(&x->lower, &x->upper))
        return 0;
    xi point, endpoints[2];
    xc_mp_interval_init(context, &point);
    xc_mp_interval_init(context, endpoints);
    xc_mp_interval_init(context, endpoints + 1);
    int s = 0;
    for (unsigned i = 0; i < 2 && !s; ++i) {
        s = xi_point(&point, i ? &x->upper : &x->lower);
        if (!s) {
            s = f(context, coefficients, &point, order, p.bits, arg);
            ++work->evaluations;
        }
        if (!s)
            s = xi_set(endpoints + i, coefficients + order);
        for (unsigned k = 2; k <= order && !s; ++k)
            s = xi_scale(endpoints + i, endpoints + i, k, 1, p);
    }
    bf_t gap, bound, other;
    bf_init(&context->bf, &gap);
    bf_init(&context->bf, &bound);
    bf_init(&context->bf, &other);
    int impossible = 0;
    if (!s) {
        s = bf_sub(&gap, &endpoints[1].lower, &endpoints[0].upper, p.bits, BF_RNDD);
        if (!s || s == BF_ST_INEXACT) {
            if (gap.sign || bf_is_zero(&gap))
                s = bf_sub(&gap, &endpoints[0].lower, &endpoints[1].upper, p.bits, BF_RNDD);
            s &= ~BF_ST_INEXACT;
        }
    }
    if (!s && !gap.sign && !bf_is_zero(&gap)) {
        s = bf_set_ui(&bound, 1);
        if (!s && (context->accuracy == XC_MP_RELATIVE || context->accuracy == XC_MP_BOTH)) {
            s = xi_magnitude(&bound, endpoints) | xi_magnitude(&other, endpoints + 1);
            if (!s && bf_cmp(&other, &bound) < 0)
                s = bf_set(&bound, &other);
            if (!s && context->accuracy == XC_MP_BOTH) {
                s = bf_set_ui(&other, 1);
                if (!s && bf_cmp(&bound, &other) > 0)
                    s = bf_set(&bound, &other);
            }
        }
        if (!s)
            s = bf_mul_2exp(&bound, -(slimb_t)bits, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
        impossible = !s && bf_cmp(&gap, &bound) > 0;
    }
    bf_delete(&gap);
    bf_delete(&bound);
    bf_delete(&other);
    xc_mp_interval_clear(&point);
    xc_mp_interval_clear(endpoints);
    xc_mp_interval_clear(endpoints + 1);
    return impossible;
}

int xc_evaluate_enclosed(xc_mp_context *context, xi *result, xc_taylor_function f, void *arg,
                         const xi *x, unsigned order, limb_t bits, xc_enclosure_work *work) {
    if (!context || !result || !f || !x || !work || !xi_valid(x) || order > 256 || bits < 2 ||
        bits > BF_PREC_MAX / 4)
        return BF_ST_INVALID_OP;
    memset(work, 0, sizeof(*work));
    work->order = order;
    bf_set_nan(&result->lower);
    bf_set_nan(&result->upper);
    xi *coefficients = coefficients_new(context, order);
    if (!coefficients)
        return BF_ST_MEM_ERROR;
    xi_precision p = {context, bits + 64};
    int s = 0;
    xi neighborhood;
    xc_mp_interval_init(context, &neighborhood);
    bf_t margin;
    bf_init(&context->bf, &margin);
    for (unsigned attempt = 0; attempt < 8; ++attempt) {
        work->working_bits = p.bits;
        if (order) {
            /* Quadrature may use one-sided derivatives at panel endpoints.
             * A derivative query must instead be valid in an open neighborhood,
             * so an abs corner cannot be reported as a right-hand derivative. */
            s = bf_set_ui(&margin, 1);
            slimb_t scale = x->lower.expn > x->upper.expn ? x->lower.expn : x->upper.expn;
            /* A nonzero neighborhood scales with x even below 1. A fixed
             * absolute radius can cross a pole or corner far from a tiny x.
             * The exponent of exact zero is a sentinel, not a scale. */
            if (bf_is_zero(&x->lower) && bf_is_zero(&x->upper))
                scale = 0;
            if (!s)
                s = bf_mul_2exp(&margin, scale - (slimb_t)p.bits, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
            if (!s)
                s = (bf_sub(&neighborhood.lower, &x->lower, &margin, p.bits, BF_RNDD) |
                     bf_add(&neighborhood.upper, &x->upper, &margin, p.bits, BF_RNDU)) &
                    ~BF_ST_INEXACT;
            if (!s) {
                s = f(context, coefficients, &neighborhood, order, p.bits, arg);
                ++work->evaluations;
            }
            if (s)
                break;
        }
        s = f(context, coefficients, x, order, p.bits, arg);
        ++work->evaluations;
        if (!s && !xi_valid(coefficients + order))
            s = BF_ST_INVALID_OP;
        if (!s)
            s = xi_set(result, coefficients + order);
        for (unsigned k = 2; k <= order && !s; ++k)
            s = xi_scale(result, result, k, 1, p);
        if (s || xi_narrow_enough(result, bits, p))
            break;
        s = XC_MP_NO_CONVERGENCE;
        if (input_width_exceeds_goal(context, f, arg, x, order, bits, coefficients, p, work))
            break;
        if (p.bits > BF_PREC_MAX / 2)
            break;
        p.bits *= 2;
    }
    bf_delete(&margin);
    xc_mp_interval_clear(&neighborhood);
    coefficients_free(coefficients, order);
    return s;
}
static int evaluate_panel(panel *r, xc_taylor_function f, void *arg, unsigned order,
                          limb_t target_bits, const bf_t *budget, size_t budget_parts,
                          xi_precision p, xc_enclosure_work *work) {
    xi *center = NULL, *range = NULL;
    xi midpoint, half, power, term, total, point, length, remainder, value;
    xi *temporary[] = {&midpoint, &half,   &power,     &term, &total,
                       &point,    &length, &remainder, &value};
    for (size_t i = 0; i < sizeof(temporary) / sizeof(*temporary); ++i)
        xc_mp_interval_init(p.context, temporary[i]);
    int s = 0;
    if (!s)
        s = exact_midpoint(&midpoint.lower, &r->domain);
    if (!s)
        s = bf_set(&midpoint.upper, &midpoint.lower);
    if (!s)
        s = bf_sub(&half.lower, &r->domain.upper, &r->domain.lower, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_mul_2exp(&half.lower, -1, BF_PREC_INF, BF_RNDN);
    if (!s)
        s = bf_set(&half.upper, &half.lower);
    int analytic = 0;
    unsigned points = order / 2;
    if (!s) {
        analytic = f == xc_expression_taylor && p.bits <= 1536;
        if (analytic)
            s = xc_expression_gauss_remainder(&remainder, &points, &r->domain, order, target_bits,
                                              budget, budget_parts, p, arg);
        if (!analytic || s == XI_ANALYTIC_UNSUPPORTED) {
            analytic = 0;
            range = coefficients_new(p.context, order);
            s = range ? f(p.context, range, &r->domain, order, p.bits, arg) : BF_ST_MEM_ERROR;
        }
        ++work->evaluations;
    }
    const xc_gauss_rule *gauss = NULL;
    if (!s && p.bits <= 1536 && (order == 32 || order == 64 || order == 128 || order == 256) &&
        (analytic || !(bf_is_zero(&range[order].lower) && bf_is_zero(&range[order].upper)))) {
        gauss = xc_gauss_get(p.context, analytic ? points : order / 2, p.bits);
        if (!gauss)
            s = BF_ST_MEM_ERROR;
    }
    if (!s && gauss) {
        if (!analytic) {
            s = xi_scale(&length, &half, 2, 1, p);
            if (!s)
                s = xi_pow_ui(&power, &length, order + 1, p);
            if (!s)
                s = xi_mul(&remainder, &power, &gauss->error_factor, p);
            if (!s)
                s = xi_mul(&remainder, &remainder, range + order, p);
        }
        /* The controller supplies an absolute budget in the answer's scale. */
        if (!s)
            s = xi_width(&r->width, &remainder, p);
        if (!s && bf_cmp(&r->width, budget) > 0)
            s = XC_MP_NO_CONVERGENCE;
        int ball_sum = 0;
        if (!s && f == xc_expression_taylor) {
            int status = xc_expression_gauss_sum(&total, &midpoint, &half, gauss, p, arg,
                                                 &work->evaluations);
            if (status != XI_ANALYTIC_UNSUPPORTED) {
                s = status;
                ball_sum = 1;
            }
        }
        if (!ball_sum) {
            if (!s)
                s = xi_integer(&total, 0);
            /* Mirrored nodes share an offset and weight. Add their function
             * enclosures before multiplying, halving the weighted products. */
            for (unsigned i = 0; i < gauss->points / 2 && !s; ++i) {
                s = xc_ball_export(&power, gauss->node + i, p);
                if (!s)
                    s = xi_mul(&power, &half, &power, p);
                if (!s)
                    s = xi_add(&point, &midpoint, &power, p);
                if (!s) {
                    s = f(p.context, &value, &point, 0, p.bits, arg);
                    ++work->evaluations;
                }
                if (!s)
                    s = xi_sub(&point, &midpoint, &power, p);
                if (!s) {
                    s = f(p.context, &term, &point, 0, p.bits, arg);
                    ++work->evaluations;
                }
                if (!s)
                    s = xi_add(&value, &value, &term, p);
                if (!s)
                    s = xc_ball_export(&term, gauss->weight + i, p);
                if (!s)
                    s = xi_mul(&term, &value, &term, p);
                if (!s)
                    s = xi_add(&total, &total, &term, p);
            }
            if (!s)
                s = xi_mul(&total, &total, &half, p);
        }
        if (!s)
            s = xi_width(&r->rounding_width, &total, p);
        if (!s)
            s = exact_midpoint(&r->estimate, &total);
        if (!s)
            s = xi_add(&total, &total, &remainder, p);
    } else if (!s) {
        center = coefficients_new(p.context, order);
        s = center ? f(p.context, center, &midpoint, order, p.bits, arg) : BF_ST_MEM_ERROR;
        ++work->evaluations;
        if (!s)
            s = xi_set(&power, &half) | xi_integer(&total, 0);
        for (unsigned k = 0; k <= order && !s; ++k) {
            if (k == order)
                s = xi_width(&r->rounding_width, &total, p);
            if (!(k & 1)) {
                const xi *coefficient = k == order ? range + k : center + k;
                s = xi_mul(&term, coefficient, &power, p);
                if (!s)
                    s = xi_scale(&term, &term, 2, k + 1, p);
                if (!s)
                    s = xi_add(&total, &total, &term, p);
            }
            if (k < order && !s)
                s = xi_mul(&power, &power, &half, p);
        }
        if (!s)
            s = exact_midpoint(&r->estimate, &total);
    }
    r->valid = !s;
    r->uses_budget = analytic;
    if (!s)
        s = xi_set(&r->integral, &total) | xi_width(&r->width, &total, p);
    for (size_t i = 0; i < sizeof(temporary) / sizeof(*temporary); ++i)
        xc_mp_interval_clear(temporary[i]);
    coefficients_free(center, order);
    coefficients_free(range, order);
    r->valid = !s;
    return s;
}
/* The root is the next panel to refine: an unproved panel takes priority,
 * otherwise the widest enclosure does. Moving a panel transfers ownership
 * of its limb buffers; no numeric data is copied by heap maintenance. */
static int panel_precedes(const panel *a, const panel *b) {
    if (a->valid != b->valid)
        return !a->valid;
    return a->valid && bf_cmp(&a->width, &b->width) > 0;
}
static void panel_heap_down(panel *panels, size_t count, size_t root) {
    while (root < count / 2) {
        size_t child = 2 * root + 1;
        if (child + 1 < count && panel_precedes(panels + child + 1, panels + child))
            ++child;
        if (!panel_precedes(panels + child, panels + root))
            break;
        panel temporary = panels[root];
        panels[root] = panels[child];
        panels[child] = temporary;
        root = child;
    }
}
static void panel_heap_up(panel *panels, size_t child) {
    while (child) {
        size_t parent = (child - 1) / 2;
        if (!panel_precedes(panels + child, panels + parent))
            break;
        panel temporary = panels[parent];
        panels[parent] = panels[child];
        panels[child] = temporary;
        child = parent;
    }
}
typedef struct {
    xi integral;
    bf_t rounding, estimate;
    size_t invalid;
} panel_sum;

static int panel_sum_update(panel_sum *sum, const panel *value, int remove, xi_precision p) {
    if (!value->valid) {
        if (remove)
            --sum->invalid;
        else
            ++sum->invalid;
        return 0;
    }
    /* These are sums of known endpoint numbers. Removing a panel subtracts
     * its lower endpoint from the lower sum and its upper endpoint from the
     * upper sum. Each directed rounding preserves the aggregate enclosure;
     * interval subtraction would incorrectly add the old panel's width. */
    bf_t lower = value->integral.lower, upper = value->integral.upper;
    bf_t rounding = value->rounding_width, estimate = value->estimate;
    if (remove) {
        bf_neg(&lower);
        bf_neg(&upper);
        bf_neg(&rounding);
        bf_neg(&estimate);
    }
    int low_status = bf_add(&sum->integral.lower, &sum->integral.lower, &lower, p.bits, BF_RNDD);
    int high_status = bf_add(&sum->integral.upper, &sum->integral.upper, &upper, p.bits, BF_RNDU);
    int status = low_status | high_status;
    status |= bf_add(&sum->rounding, &sum->rounding, &rounding, p.bits, BF_RNDU);
    status |= bf_add(&sum->estimate, &sum->estimate, &estimate, p.bits, BF_RNDN);
    /* Keep aggregate roundoff in the precision controller's error budget.
     * Directed addition loses at most one ulp for each inexact endpoint. */
    const bf_t *endpoints[] = {&sum->integral.lower, &sum->integral.upper};
    int flags[] = {low_status, high_status};
    uint32_t leading_bit = UINT32_C(0x80000000);
    for (unsigned i = 0; i < 2 && !(status & ~BF_ST_INEXACT); ++i) {
        if (!(flags[i] & BF_ST_INEXACT))
            continue;
        bf_t ulp = {.ctx = &p.context->bf,
                    .sign = 0,
                    .expn = endpoints[i]->expn - (slimb_t)p.bits + 1,
                    .len = 1,
                    .tab = &leading_bit};
        status |= bf_add(&sum->rounding, &sum->rounding, &ulp, p.bits, BF_RNDU);
    }
    return status & ~BF_ST_INEXACT;
}
static int panels_sum(panel_sum *sum, panel *panels, size_t count, xi_precision p) {
    bf_set_zero(&sum->integral.lower, 0);
    bf_set_zero(&sum->integral.upper, 0);
    bf_set_zero(&sum->rounding, 0);
    bf_set_zero(&sum->estimate, 0);
    sum->invalid = 0;
    int status = 0;
    for (size_t i = 0; i < count && !status; ++i)
        status = panel_sum_update(sum, panels + i, 0, p);
    for (size_t i = count / 2; i > 0; --i)
        panel_heap_down(panels, count, i - 1);
    return status;
}
static int panels_refresh(panel_sum *sum, panel *panels, size_t count, xc_taylor_function f,
                          void *arg, unsigned order, limb_t bits, const bf_t *budget,
                          xi_precision p, xc_enclosure_work *work) {
    int status = 0;
    for (size_t i = 0; i < count && !status; ++i)
        status = evaluate_panel(panels + i, f, arg, order, bits, budget, count, p, work) &
                 BF_ST_MEM_ERROR;
    return status ? status : panels_sum(sum, panels, count, p);
}
static int integrate(xc_mp_context *context, xi *result, xc_taylor_function f, void *arg,
                     const bf_t *a, const bf_t *b, limb_t bits, size_t capacity,
                     limb_t minimum_bits, xc_enclosure_work *work) {
    if (!context || !result || !f || !a || !b || !work || !capacity || bits < 2 ||
        bits > BF_PREC_MAX - 256 || capacity > SIZE_MAX / sizeof(panel) || !bf_is_finite(a) ||
        !bf_is_finite(b))
        return BF_ST_INVALID_OP;
    memset(work, 0, sizeof(*work));
    bf_set_nan(&result->lower);
    bf_set_nan(&result->upper);
    xi_precision p = {context, bits + 64};
    if (p.bits < minimum_bits)
        p.bits = minimum_bits;
    /* Equal lower endpoints can still have different upper endpoints. The
     * bounds wrapper needs this precision for their uncertainty correction. */
    work->working_bits = p.bits;
    if (bf_cmp(a, b) == 0)
        return xi_integer(result, 0);
    int reverse = bf_cmp(a, b) > 0;
    unsigned order = bits <= 64 ? 32 : bits <= 160 ? 64 : bits <= 640 ? 128 : 256;
    if (f != xc_expression_taylor && order > 128)
        order = 128;
    order += (order & 1);
    work->order = order;
    size_t allocated = capacity < 16 ? capacity : 16;
    panel *panels = malloc(allocated * sizeof(*panels));
    if (!panels)
        return BF_ST_MEM_ERROR;
    size_t initialized = 1, count = 1;
    bf_t budget, candidate_budget;
    bf_init(&context->bf, &budget);
    bf_init(&context->bf, &candidate_budget);
    int s = bf_set_ui(&budget, 1);
    s |= bf_mul_2exp(&budget, -(slimb_t)bits - 5, BF_PREC_INF, BF_RNDN);
    panel_init(panels, context);
    s |= bf_set(&panels[0].domain.lower, reverse ? b : a) |
         bf_set(&panels[0].domain.upper, reverse ? a : b);
    if (!s && context->accuracy == XC_MP_RELATIVE) {
        /* A range enclosure supplies the scale before the first quadrature.
         * It only schedules work: acceptance still checks the final interval. */
        xi range;
        xc_mp_interval_init(context, &range);
        int hint = f(context, &range, &panels[0].domain, 0, p.bits, arg);
        ++work->evaluations;
        if (!hint)
            hint = xi_magnitude(&candidate_budget, &range);
        if (!hint && !bf_is_zero(&candidate_budget)) {
            hint = bf_sub(&range.lower, &panels[0].domain.upper, &panels[0].domain.lower, p.bits,
                          BF_RNDU);
            hint |= bf_mul(&candidate_budget, &candidate_budget, &range.lower, p.bits, BF_RNDU);
            hint |= bf_mul_2exp(&candidate_budget, -(slimb_t)bits - 5, p.bits, BF_RNDU);
            if (!(hint & ~BF_ST_INEXACT))
                s = bf_set(&budget, &candidate_budget);
        }
        s |= hint & BF_ST_MEM_ERROR;
        xc_mp_interval_clear(&range);
    }
    if (!s)
        s = evaluate_panel(panels, f, arg, order, bits, &budget, 1, p, work) & BF_ST_MEM_ERROR;
    panel_sum sum;
    xc_mp_interval_init(context, &sum.integral);
    bf_init(&context->bf, &sum.rounding);
    bf_init(&context->bf, &sum.estimate);
    bf_t mid, total_width;
    bf_init(&context->bf, &mid);
    bf_init(&context->bf, &total_width);
    if (!s)
        s = panels_sum(&sum, panels, count, p);
    unsigned precision_increases = 0;
    size_t refreshed_parts = 1;
    while (!s) {
        int complete = !sum.invalid;
        if (complete && xi_narrow_enough(&sum.integral, bits, p)) {
            s = reverse ? xi_neg(result, &sum.integral) : xi_set(result, &sum.integral);
            break;
        }
        if (complete && context->accuracy != XC_MP_ABSOLUTE && !bf_is_zero(&sum.estimate)) {
            /* The quadrature center survives even when a loose remainder
             * straddles zero. Use it to schedule the next error budget. */
            slimb_t exponent = context->accuracy == XC_MP_RELATIVE || sum.estimate.expn < 1
                                   ? sum.estimate.expn - 1
                                   : 0;
            s = bf_set_ui(&candidate_budget, 1);
            s |= bf_mul_2exp(&candidate_budget, exponent - (slimb_t)bits - 5, BF_PREC_INF, BF_RNDN);
            if (!s && bf_cmp(&candidate_budget, &budget) < 0) {
                s = bf_set(&budget, &candidate_budget);
                if (!s)
                    s = panels_refresh(&sum, panels, count, f, arg, order, bits, &budget, p, work);
                refreshed_parts = count;
                continue;
            }
        }
        if (complete && p.context->accuracy >= XC_MP_RELATIVE && xi_zero_in(&sum.integral)) {
            if (precision_increases == 8 || p.bits > (BF_PREC_MAX - 256) / 2) {
                s = XC_MP_NO_CONVERGENCE;
                break;
            }
            /* Cancellation needs a smaller absolute remainder. More mantissa
             * bits are useful only when rounding, rather than truncation,
             * dominates; the rounding test below handles that case. */
            s = xi_width(&total_width, &sum.integral, p);
            s |= bf_mul_2exp(&total_width, -2, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
            if (!s && bf_cmp(&sum.rounding, &total_width) > 0) {
                p.bits += bits;
                work->working_bits = p.bits;
            }
            ++precision_increases;
            s |= bf_mul_2exp(&budget, -(slimb_t)bits, BF_PREC_INF, BF_RNDN);
            if (!s)
                s = panels_refresh(&sum, panels, count, f, arg, order, bits, &budget, p, work);
            refreshed_parts = count;
            continue;
        }
        if (complete && p.context->accuracy != XC_MP_ABSOLUTE && !xi_zero_in(&sum.integral)) {
            const bf_t *near = bf_cmpu(&sum.integral.lower, &sum.integral.upper) < 0
                                   ? &sum.integral.lower
                                   : &sum.integral.upper;
            slimb_t exponent =
                context->accuracy == XC_MP_RELATIVE || near->expn < 1 ? near->expn - 1 : 0;
            s = bf_set_ui(&candidate_budget, 1);
            s |= bf_mul_2exp(&candidate_budget, exponent - (slimb_t)bits - 5, BF_PREC_INF, BF_RNDN);
            if (!s && bf_cmp(&candidate_budget, &budget) < 0) {
                s = bf_set(&budget, &candidate_budget);
                if (!s)
                    s = panels_refresh(&sum, panels, count, f, arg, order, bits, &budget, p, work);
                refreshed_parts = count;
                continue;
            }
        }
        if (complete && precision_increases < 8 && p.bits < (BF_PREC_MAX - 256) / 2) {
            s = xi_width(&total_width, &sum.integral, p);
            s |= bf_mul_2exp(&total_width, -2, p.bits, BF_RNDU) & ~BF_ST_INEXACT;
            if (!s && bf_cmp(&sum.rounding, &total_width) > 0) {
                p.bits *= 2;
                work->working_bits = p.bits;
                ++precision_increases;
                s = panels_refresh(&sum, panels, count, f, arg, order, bits, &budget, p, work);
                refreshed_parts = count;
                continue;
            }
        }
        /* Share the global error budget between panels. Equal shares avoid
         * imposing exponentially tiny budgets near an integrable endpoint
         * singularity. Refresh older panels only when the summed enclosure
         * actually needs tightening. The final sum is always checked. */
        if (complete && refreshed_parts <= count / 2) {
            for (size_t i = 0; i < count && !s; ++i)
                if (panels[i].uses_budget)
                    s = evaluate_panel(panels + i, f, arg, order, bits, &budget, count, p, work) &
                        BF_ST_MEM_ERROR;
            if (!s)
                s = panels_sum(&sum, panels, count, p);
            refreshed_parts = count;
            continue;
        }
        if (count == capacity) {
            s = XC_MP_NO_CONVERGENCE;
            break;
        }
        if (count == allocated) {
            size_t next = allocated <= capacity / 2 ? 2 * allocated : capacity;
            panel *grown = realloc(panels, next * sizeof(*panels));
            if (!grown) {
                s = BF_ST_MEM_ERROR;
                break;
            }
            panels = grown;
            allocated = next;
        }
        panel *left = panels, *right = panels + count;
        s = exact_midpoint(&mid, &left->domain);
        if (s || bf_cmp(&mid, &left->domain.lower) <= 0 || bf_cmp(&mid, &left->domain.upper) >= 0) {
            s = XC_MP_NO_CONVERGENCE;
            break;
        }
        s = panel_sum_update(&sum, left, 1, p);
        if (s)
            break;
        panel_init(right, context);
        ++initialized;
        s = bf_set(&right->domain.lower, &mid) | bf_set(&right->domain.upper, &left->domain.upper);
        s |= bf_set(&left->domain.upper, &mid);
        if (!s) {
            s = evaluate_panel(left, f, arg, order, bits, &budget, count + 1, p, work) &
                BF_ST_MEM_ERROR;
            if (!s)
                s = evaluate_panel(right, f, arg, order, bits, &budget, count + 1, p, work) &
                    BF_ST_MEM_ERROR;
            if (!s)
                s = panel_sum_update(&sum, left, 0, p);
            if (!s)
                s = panel_sum_update(&sum, right, 0, p);
            panel_heap_down(panels, count, 0);
            panel_heap_up(panels, count);
            ++count;
        }
    }
    work->panels = count;
    bf_delete(&mid);
    bf_delete(&sum.rounding);
    bf_delete(&total_width);
    bf_delete(&sum.estimate);
    bf_delete(&budget);
    bf_delete(&candidate_budget);
    xc_mp_interval_clear(&sum.integral);
    for (size_t i = 0; i < initialized; ++i) {
        xc_mp_interval_clear(&panels[i].domain);
        xc_mp_interval_clear(&panels[i].integral);
        bf_delete(&panels[i].width);
        bf_delete(&panels[i].rounding_width);
        bf_delete(&panels[i].estimate);
    }
    free(panels);
    return s;
}
int xc_integrate_enclosed(xc_mp_context *context, xi *result, xc_taylor_function f, void *arg,
                          const bf_t *a, const bf_t *b, limb_t bits, size_t capacity,
                          xc_enclosure_work *work) {
    return integrate(context, result, f, arg, a, b, bits, capacity, 0, work);
}
int xi_integrate_bounds(xc_mp_context *context, xi *result, xc_taylor_function f, void *arg,
                        const xi *a, const xi *b, limb_t bits, size_t capacity, limb_t minimum_bits,
                        xc_enclosure_work *work) {
    if (!a || !b || !xi_valid(a) || !xi_valid(b) || bits < 2 || bits > BF_PREC_MAX / 4)
        return BF_ST_INVALID_OP;
    int s = integrate(context, result, f, arg, &a->lower, &b->lower, bits + 8, capacity,
                      minimum_bits, work);
    if (s)
        return s;
    xi_precision p = {context, work->working_bits};
    xi length, range, correction;
    xc_mp_interval_init(context, &length);
    xc_mp_interval_init(context, &range);
    xc_mp_interval_init(context, &correction);
    const xi *endpoints[] = {a, b};
    for (unsigned i = 0; i < 2 && !s; ++i) {
        if (bf_cmp(&endpoints[i]->lower, &endpoints[i]->upper) == 0)
            continue;
        s = xi_integer(&length, 0);
        if (!s)
            s = xi_width(&length.upper, endpoints[i], p);
        if (!s) {
            s = f(context, &range, endpoints[i], 0, p.bits, arg);
            ++work->evaluations;
        }
        if (!s)
            s = xi_mul(&correction, &length, &range, p);
        if (!s)
            s = i ? xi_add(result, result, &correction, p) : xi_sub(result, result, &correction, p);
    }
    if (!s && !xi_narrow_enough(result, bits, p))
        s = XC_MP_NO_CONVERGENCE;
    xc_mp_interval_clear(&length);
    xc_mp_interval_clear(&range);
    xc_mp_interval_clear(&correction);
    return s;
}
int xc_integrate_enclosed_bounds(xc_mp_context *context, xi *result, xc_taylor_function f,
                                 void *arg, const xi *a, const xi *b, limb_t bits, size_t capacity,
                                 xc_enclosure_work *work) {
    return xi_integrate_bounds(context, result, f, arg, a, b, bits, capacity, 0, work);
}
static int interval_sign(const xi *a) {
    if (!xi_valid(a))
        return 0;
    if (a->upper.sign && !bf_is_zero(&a->upper))
        return -1;
    if (!a->lower.sign && !bf_is_zero(&a->lower))
        return 1;
    return 0;
}
int xc_root_enclosed(xc_mp_context *context, xi *result, xc_taylor_function f, void *arg,
                     const bf_t *a, const bf_t *b, limb_t bits, size_t limit,
                     xc_enclosure_work *work) {
    if (!context || !result || !f || !a || !b || !work || !limit || bits < 2 ||
        bits > BF_PREC_MAX - 256 || !bf_is_finite(a) || !bf_is_finite(b) || bf_cmp(a, b) >= 0)
        return BF_ST_INVALID_OP;
    memset(work, 0, sizeof(*work));
    bf_set_nan(&result->lower);
    bf_set_nan(&result->upper);
    xi_precision p = {context, bits + 96};
    work->working_bits = p.bits;
    xi domain, point, ends[2], whole[2], value, quotient, next;
    xi *v[] = {&domain, &point, ends, ends + 1, whole, whole + 1, &value, &quotient, &next};
    for (size_t i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_init(context, v[i]);
    int s = bf_set(&domain.lower, a) | bf_set(&domain.upper, b);
    if (!s) {
        s = f(context, whole, &domain, 0, p.bits, arg);
        ++work->evaluations;
    }
    if (!s) {
        int derivative_status = f(context, whole, &domain, 1, p.bits, arg);
        ++work->evaluations;
        if (derivative_status & BF_ST_MEM_ERROR)
            s = derivative_status;
        work->unique_root = !derivative_status && xi_valid(whole + 1) && !xi_zero_in(whole + 1);
    }
    if (!s) {
        s = xi_point(&point, a);
        if (!s)
            s = f(context, ends, &point, 0, p.bits, arg);
        ++work->evaluations;
    }
    if (!s) {
        s = xi_point(&point, b);
        if (!s)
            s = f(context, ends + 1, &point, 0, p.bits, arg);
        ++work->evaluations;
    }
    int left_sign = interval_sign(ends), right_sign = interval_sign(ends + 1);
    if (!s && bf_is_zero(&ends[0].lower) && bf_is_zero(&ends[0].upper)) {
        s = xi_point(result, a);
        goto finished;
    }
    if (!s && bf_is_zero(&ends[1].lower) && bf_is_zero(&ends[1].upper)) {
        s = xi_point(result, b);
        goto finished;
    }
    if (!s && (!left_sign || !right_sign || left_sign == right_sign))
        s = BF_ST_INVALID_OP;
    size_t iteration = 0;
    for (; iteration < limit && !s; ++iteration) {
        if (xi_narrow_enough(&domain, bits, p)) {
            s = xi_set(result, &domain);
            break;
        }
        s = exact_midpoint(&point.lower, &domain);
        if (!s)
            s = bf_set(&point.upper, &point.lower);
        if (!s) {
            s = f(context, &value, &point, 0, p.bits, arg);
            ++work->evaluations;
        }
        if (s)
            break;
        if (bf_is_zero(&value.lower) && bf_is_zero(&value.upper)) {
            s = xi_set(result, &point);
            break;
        }
        int derivative_status = f(context, whole, &domain, 1, p.bits, arg);
        ++work->evaluations;
        if (derivative_status & BF_ST_MEM_ERROR) {
            s = derivative_status;
            break;
        }
        if (!derivative_status && xi_valid(whole + 1) && !xi_zero_in(whole + 1)) {
            s = xi_div(&quotient, &value, whole + 1, p);
            if (!s)
                s = xi_sub(&next, &point, &quotient, p);
            if (!s) {
                int changed = 0;
                if (bf_cmp(&next.lower, &domain.lower) > 0) {
                    s |= bf_set(&domain.lower, &next.lower);
                    changed = 1;
                }
                if (bf_cmp(&next.upper, &domain.upper) < 0) {
                    s |= bf_set(&domain.upper, &next.upper);
                    changed = 1;
                }
                if (!xi_valid(&domain)) {
                    s = BF_ST_INVALID_OP;
                    break;
                }
                if (changed)
                    continue;
            }
        }
        if (s)
            break;
        int middle_sign = interval_sign(&value);
        if (!middle_sign) {
            s = XC_MP_NO_CONVERGENCE;
            break;
        }
        if (middle_sign == left_sign)
            s = bf_set(&domain.lower, &point.lower);
        else
            s = bf_set(&domain.upper, &point.upper);
    }
    /* Newton or bisection can finish on the last allowed update. */
    if (!s && iteration == limit)
        s = xi_narrow_enough(&domain, bits, p) ? xi_set(result, &domain)
                                               : (int)XC_MP_NO_CONVERGENCE;
    work->panels = iteration;
    work->order = 1;
finished:
    for (size_t i = 0; i < sizeof(v) / sizeof(*v); ++i)
        xc_mp_interval_clear(v[i]);
    return s;
}

typedef struct {
    xc_taylor_function numerator;
    void *argument;
    const xi *pole;
} pv_function;

static int pv_quotient(xc_mp_context *context, xi *r, const xi *x, unsigned order, limb_t bits,
                       void *opaque) {
    pv_function *pv = opaque;
    if (order >= 256)
        return BF_ST_INVALID_OP;
    xi_precision p = {context, bits};
    xi difference, hull, at_pole;
    xc_mp_interval_init(context, &difference);
    xc_mp_interval_init(context, &hull);
    xc_mp_interval_init(context, &at_pole);
    xi *coefficients = coefficients_new(context, order + 1);
    int s = coefficients ? xi_sub(&difference, x, pv->pole, p) : BF_ST_MEM_ERROR;
    if (!s && xi_zero_in(&difference)) {
        s = bf_set(&hull.lower,
                   bf_cmp(&x->lower, &pv->pole->lower) < 0 ? &x->lower : &pv->pole->lower);
        s |= bf_set(&hull.upper,
                    bf_cmp(&x->upper, &pv->pole->upper) > 0 ? &x->upper : &pv->pole->upper);
        if (!s)
            s = pv->numerator(context, coefficients, &hull, order + 1, bits, pv->argument);
        /* g^(k)(x)/k! = (k+1) integral_0^1 t^k f^(k+1)(c+t(x-c))/(k+1)! dt.
         * The nonnegative weights integrate to one, including exactly x=c. */
        for (unsigned k = 0; k <= order && !s; ++k)
            s = xi_set(r + k, coefficients + k + 1);
    } else if (!s) {
        s = pv->numerator(context, coefficients, x, order, bits, pv->argument);
        if (!s)
            s = pv->numerator(context, &at_pole, pv->pole, 0, bits, pv->argument);
        if (!s)
            s = xi_sub(r, coefficients, &at_pole, p);
        if (!s)
            s = xi_div(r, r, &difference, p);
        for (unsigned k = 1; k <= order && !s; ++k) {
            s = xi_sub(r + k, coefficients + k, r + k - 1, p);
            if (!s)
                s = xi_div(r + k, r + k, &difference, p);
        }
    }
    coefficients_free(coefficients, order + 1);
    xc_mp_interval_clear(&difference);
    xc_mp_interval_clear(&hull);
    xc_mp_interval_clear(&at_pole);
    return s;
}

int xc_pv_enclosed(xc_mp_context *context, xi *result, xc_taylor_function f, void *arg, const xi *a,
                   const xi *b, const xi *pole, limb_t bits, size_t capacity,
                   xc_enclosure_work *work) {
    if (!context || !result || !f || !work || !a || !b || !pole || !xi_valid(a) || !xi_valid(b) ||
        !xi_valid(pole) || bf_cmp(&a->upper, &pole->lower) >= 0 ||
        bf_cmp(&pole->upper, &b->lower) >= 0 || bits < 2 || bits > BF_PREC_MAX / 4)
        return BF_ST_INVALID_OP;
    pv_function regular = {f, arg, pole};
    xi regular_integral, left, right, logarithm, at_pole;
    xi *values[] = {&regular_integral, &left, &right, &logarithm, &at_pole};
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_init(context, values[i]);
    int s = 0;
    limb_t requested = bits + 32;
    memset(work, 0, sizeof(*work));
    for (unsigned attempt = 0; attempt < 6; ++attempt) {
        xc_enclosure_work partial = {0};
        /* The regularized quotient requests one extra numerator derivative. */
        s = xc_integrate_enclosed_bounds(context, &regular_integral, pv_quotient, &regular, a, b,
                                         requested, capacity, &partial);
        work->panels = partial.panels;
        work->evaluations += partial.evaluations;
        work->working_bits = partial.working_bits;
        work->order = partial.order;
        if (s)
            break;
        xi_precision p = {context, partial.working_bits};
        s = xi_sub(&left, pole, a, p) | xi_sub(&right, b, pole, p);
        if (!s)
            s = xi_div(&right, &right, &left, p);
        if (!s)
            s = xi_log(&logarithm, &right, p);
        if (!s) {
            s = f(context, &at_pole, pole, 0, p.bits, arg);
            ++work->evaluations;
        }
        if (!s)
            s = xi_mul(&logarithm, &logarithm, &at_pole, p);
        if (!s)
            s = xi_add(result, &regular_integral, &logarithm, p);
        if (s || xi_narrow_enough(result, bits, p))
            break;
        s = XC_MP_NO_CONVERGENCE;
        if (requested > BF_PREC_MAX / 4)
            break;
        requested *= 2;
    }
    for (unsigned i = 0; i < 5; ++i)
        xc_mp_interval_clear(values[i]);
    return s;
}
