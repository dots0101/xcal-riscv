/* SPDX-License-Identifier: MIT */
#include "calculus_command.h"
#include "xc_expression.h"
#include <errno.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

void xc_calculus_usage(void) {
    fputs("  xcal eval EXPRESSION X [bits]\n"
          "  xcal differentiate EXPRESSION X [bits [ORDER]]\n"
          "  xcal integrate EXPRESSION A B [bits]\n"
          "  xcal integrate-weighted REGULAR LEFT_NUM LEFT_DEN RIGHT_NUM RIGHT_DEN [bits]\n"
          "  xcal root EXPRESSION LO HI [bits [DERIVATIVE]]\n"
          "  xcal pv NUMERATOR A B POLE [bits [REGULARIZED_QUOTIENT]]\n"
          "  xcal pv-infinity EXPRESSION [bits]\n"
          "Results are certified enclosures by default. Use --estimate where supported.\n"
          "Differentiation and weighted integrals require certified mode.\n"
          "Accuracy: --absolute, --relative, or --both. Default: both when zero is excluded,\n"
          "absolute otherwise. Strict relative accuracy never accepts an unresolved zero.\n"
          "Quote expressions containing spaces. Infinite bounds: -inf and inf.\n"
          "PV integrates NUMERATOR(x)/(x-POLE). Default precision: 128 bits.\n",
          stderr);
}

enum operation { EVAL, INTEGRATE, ROOT, PV, INFINITY_PV, DERIVATIVE, WEIGHTED };

/* required includes the executable and command. Optional arguments follow
 * the last required one, before the trailing accuracy and mode switches. */
static const struct {
    const char *name;
    enum operation mode;
    int required;
} commands[] = {
    {"eval", EVAL, 4},
    {"differentiate", DERIVATIVE, 4},
    {"integrate", INTEGRATE, 5},
    {"integrate-weighted", WEIGHTED, 7},
    {"root", ROOT, 5},
    {"pv", PV, 6},
    {"pv-infinity", INFINITY_PV, 3},
};

typedef struct {
    enum operation mode;
    enum xc_mp_accuracy accuracy;
    unsigned long bits;
    unsigned derivative_order;
    int certified;
    int weights[4];
    const char *auxiliary;
} request;

static int parse_request(int argc, char **argv, request *query) {
    if (argc < 2)
        return -1;
    int certified = 1, mode_seen = 0, goal_seen = 0;
    enum xc_mp_accuracy accuracy = XC_MP_MIXED;
    while (argc > 2) {
        const char *option = argv[argc - 1];
        if (!strcmp(option, "--estimate") || !strcmp(option, "--certified")) {
            int requested = !strcmp(option, "--certified");
            if (mode_seen && requested != certified) {
                fputs("Conflicting result modes.\n", stderr);
                return 2;
            }
            mode_seen = 1;
            certified = requested;
        } else {
            enum xc_mp_accuracy requested = !strcmp(option, "--absolute")   ? XC_MP_ABSOLUTE
                                            : !strcmp(option, "--relative") ? XC_MP_RELATIVE
                                            : !strcmp(option, "--both")     ? XC_MP_BOTH
                                                                            : XC_MP_MIXED;
            if (requested == XC_MP_MIXED)
                break;
            if (goal_seen && accuracy != requested) {
                fputs("Choose one accuracy policy.\n", stderr);
                return 2;
            }
            goal_seen = 1;
            accuracy = requested;
        }
        --argc;
    }
    if (!certified && accuracy != XC_MP_MIXED) {
        fputs("Accuracy policies require certified enclosures.\n", stderr);
        return 2;
    }
    size_t i = 0;
    while (i < sizeof(commands) / sizeof(commands[0]) && strcmp(argv[1], commands[i].name))
        ++i;
    if (i == sizeof(commands) / sizeof(commands[0]))
        return -1; /* Let the file-based commands handle other names. */
    enum operation mode = commands[i].mode;
    int required = commands[i].required;
    if (mode == DERIVATIVE && !certified) {
        fputs("Differentiation requires certified mode.\n", stderr);
        return 2;
    }
    if (mode == WEIGHTED && !certified) {
        fputs("Weighted integration returns certified enclosures.\n", stderr);
        return 2;
    }
    int maximum = required + ((mode == ROOT || mode == PV || mode == DERIVATIVE) ? 2 : 1);
    if (argc < required || argc > maximum) {
        xc_calculus_usage();
        return 2;
    }
    if (certified && mode != DERIVATIVE && argc == required + 2) {
        fputs("Certified mode uses automatic derivatives; omit the auxiliary expression.\n",
              stderr);
        return 2;
    }
    unsigned long bits = 128;
    if (argc > required) {
        char *end;
        errno = 0;
        bits = strtoul(argv[required], &end, 10);
        if (errno || end == argv[required] || *end || bits < 32 || bits > 1000000) {
            fputs("Precision must be an integer from 32 to 1000000 bits.\n", stderr);
            return 2;
        }
    }
    *query = (request){.mode = mode,
                       .certified = certified,
                       .accuracy = accuracy,
                       .bits = bits,
                       .derivative_order = 1};
    if (mode == WEIGHTED)
        for (unsigned i = 0; i < 4; ++i) {
            char *end;
            errno = 0;
            long n = strtol(argv[3 + i], &end, 10);
            if (errno || end == argv[3 + i] || *end || n < INT_MIN || n > INT_MAX ||
                ((i & 1) && n <= 0)) {
                fputs("Weights require integer numerators and positive denominators.\n", stderr);
                return 2;
            }
            query->weights[i] = (int)n;
        }
    if (mode == DERIVATIVE && argc == required + 2) {
        char *end;
        errno = 0;
        unsigned long n = strtoul(argv[required + 1], &end, 10);
        if (errno || end == argv[required + 1] || *end || n > 256) {
            fputs("Derivative order must be 0 through 256.\n", stderr);
            return 2;
        }
        query->derivative_order = (unsigned)n;
    } else if (argc == required + 2) {
        query->auxiliary = argv[required + 1];
    }
    return 0;
}

typedef struct {
    xc_expression *function, *auxiliary;
} expression_pair;

static int function(xc_mp_context *c, bf_t *y, const bf_t *x, limb_t p, void *arg) {
    return xc_expression_eval(c, y, x, p, ((expression_pair *)arg)->function);
}

static int auxiliary(xc_mp_context *c, bf_t *y, const bf_t *x, limb_t p, void *arg) {
    return xc_expression_eval(c, y, x, p, ((expression_pair *)arg)->auxiliary);
}

static int number(bf_t *value, const char *text, limb_t precision) {
    const char *end;
    int status = bf_atof(value, text, &end, 10, precision, BF_RNDN);
    return end != text && !*end && !(status & ~BF_ST_INEXACT) && !bf_is_nan(value);
}

/* Certification includes the decimal text consumed by the caller. Round
 * outward, parse both endpoints again, and check their combined width. */
static int print_bounds(xc_mp_context *c, const xc_mp_interval *enclosure,
                        const xc_enclosure_work *work, unsigned long bits) {
    int code = 0;
    enum xc_mp_accuracy accuracy = c->accuracy;
    slimb_t exponent = enclosure->lower.expn > enclosure->upper.expn ? enclosure->lower.expn
                                                                     : enclosure->upper.expn;
    uint64_t output_bits = bits + 64;
    if (accuracy != XC_MP_RELATIVE && exponent > 0)
        output_bits += (uint64_t)exponent;
    unsigned digits =
        output_bits > 30000000 ? 0 : (unsigned)((output_bits * 30103 + 99999) / 100000);
    char *lower = xc_enclosure_decimal(&enclosure->lower, digits, 0);
    char *upper = xc_enclosure_decimal(&enclosure->upper, digits, 1);
    xc_mp_interval printed_lower, printed_upper;
    xc_mp_interval_init(c, &printed_lower);
    xc_mp_interval_init(c, &printed_upper);
    int printed_ok = lower && upper &&
                     !xc_mp_interval_parse(&printed_lower, lower, (limb_t)digits * 4 + 64) &&
                     !xc_mp_interval_parse(&printed_upper, upper, (limb_t)digits * 4 + 64);
    if (printed_ok) {
        printed_ok = !bf_set(&printed_lower.upper, &printed_upper.upper) &&
                     xc_enclosure_meets_accuracy(c, &printed_lower, (limb_t)bits);
    }
    if (!printed_ok) {
        code = 4;
        fputs("Could not produce checked outward decimal bounds.\n", stderr);
    } else {
        const char *goals[] = {"mixed", "absolute", "relative", "both"};
        printf("{\"lower\":\"%s\",\"upper\":\"%s\",\"guarantee\":\"enclosure\","
               "\"accuracy_goal\":\"%s\",\"precision_bits\":%lu,\"working_bits\":%lu,"
               "\"panels\":%zu,"
               "\"function_evaluations\":%zu,\"unique_root\":%s}\n",
               lower, upper, goals[accuracy], bits, (unsigned long)work->working_bits, work->panels,
               work->evaluations, work->unique_root ? "true" : "false");
    }
    bf_free(&c->bf, lower);
    bf_free(&c->bf, upper);
    xc_mp_interval_clear(&printed_lower);
    xc_mp_interval_clear(&printed_upper);
    return code;
}

static int solve_enclosed(xc_mp_context *c, const request *query, char **argv,
                          xc_expression *expression) {
    const enum operation mode = query->mode;
    const limb_t precision = (limb_t)query->bits;
    const int *weights = query->weights;
    int status = 0;
    xc_mp_interval left, right, enclosure, center;
    xc_mp_interval_init(c, &left);
    xc_mp_interval_init(c, &right);
    xc_mp_interval_init(c, &enclosure);
    xc_mp_interval_init(c, &center);
    xc_enclosure_work work = {0};
    limb_t input_bits = precision + 128, solve_bits = precision + 8;
    size_t evaluations = 0, panels = 0;
    limb_t maximum_working_bits = 0;
    for (unsigned attempt = 0; attempt < 4; ++attempt) {
        work = (xc_enclosure_work){0};
        status = 0;
        if (mode != INFINITY_PV && mode != WEIGHTED)
            status = xc_mp_interval_parse(&left, argv[3], input_bits);
        if (!status && mode != EVAL && mode != DERIVATIVE && mode != INFINITY_PV &&
            mode != WEIGHTED)
            status = xc_mp_interval_parse(&right, argv[4], input_bits);
        if (!status && mode == PV)
            status = xc_mp_interval_parse(&center, argv[5], input_bits);
        if (!status && mode == WEIGHTED)
            status = xc_expression_integrate_weighted_enclosed(
                c, &enclosure, expression, weights[0], (unsigned)weights[1], weights[2],
                (unsigned)weights[3], solve_bits, 4096, &work);
        else if (!status && mode == INFINITY_PV)
            status = xc_expression_infinity_pv_enclosed(c, &enclosure, expression, solve_bits, 4096,
                                                        &work);
        else if (!status && mode == INTEGRATE)
            status = xc_expression_integrate_enclosed(c, &enclosure, expression, &left, &right,
                                                      solve_bits, 4096, &work);
        else if (!status && mode == PV)
            status = xc_pv_enclosed(c, &enclosure, xc_expression_taylor, expression, &left, &right,
                                    &center, solve_bits, 4096, &work);
        else if (!status && mode == ROOT)
            status = xc_root_enclosed(c, &enclosure, xc_expression_taylor, expression, &left.upper,
                                      &right.lower, solve_bits, 4096, &work);
        else if (!status)
            status = xc_evaluate_enclosed(c, &enclosure, xc_expression_taylor, expression, &left,
                                          mode == DERIVATIVE ? query->derivative_order : 0,
                                          solve_bits, &work);
        evaluations += work.evaluations;
        panels += work.panels;
        if (maximum_working_bits < work.working_bits)
            maximum_working_bits = work.working_bits;
        /* A decimal extremely close to a pole can initially round
         * across it. Reparse before declaring an unproved point domain.
         * Never narrow the caller's intervals in the library itself. */
        int retry_point = (mode == EVAL || mode == DERIVATIVE) &&
                          (status == BF_ST_DIVIDE_ZERO || status == BF_ST_INVALID_OP);
        if ((status != XC_MP_NO_CONVERGENCE && !retry_point) || mode == INFINITY_PV)
            break;
        int uncertain = bf_cmp(&left.lower, &left.upper) != 0;
        if (mode != EVAL && mode != DERIVATIVE)
            uncertain |= bf_cmp(&right.lower, &right.upper) != 0;
        if (mode == PV)
            uncertain |= bf_cmp(&center.lower, &center.upper) != 0;
        if (!uncertain)
            break;
        /* CLI decimals denote exact decimal values. Unlike caller-owned
         * API intervals, they can be reparsed after severe cancellation. */
        input_bits *= 2;
    }
    work.evaluations = evaluations;
    work.panels = panels;
    work.working_bits = maximum_working_bits;
    int code = status ? 4 : print_bounds(c, &enclosure, &work, query->bits);
    if (status)
        fprintf(stderr,
                "Could not certify the requested result: status=%u, panels=%zu, "
                "working_bits=%lu.\n",
                (unsigned)status, work.panels, (unsigned long)work.working_bits);
    xc_mp_interval_clear(&left);
    xc_mp_interval_clear(&right);
    xc_mp_interval_clear(&enclosure);
    xc_mp_interval_clear(&center);
    return code;
}

static int solve_estimate(xc_mp_context *c, const request *query, char **argv,
                          expression_pair *expressions) {
    const enum operation mode = query->mode;
    const unsigned long bits = query->bits;
    const limb_t precision = (limb_t)bits;
    int code = 2, status = 0;
    unsigned iterations = 0;
    bf_t a, b, pole, value;
    bf_init(&c->bf, &a);
    bf_init(&c->bf, &b);
    bf_init(&c->bf, &pole);
    bf_init(&c->bf, &value);
    if (mode != INFINITY_PV && !number(&a, argv[3], precision + 64))
        goto invalid;
    if (mode != INFINITY_PV && mode != EVAL && !number(&b, argv[4], precision + 64))
        goto invalid;
    if (mode == PV && !number(&pole, argv[5], precision + 64))
        goto invalid;
    if (mode == EVAL)
        status = function(c, &value, &a, precision, expressions);
    else if (mode == ROOT)
        status = xc_mp_root(c, &value, function, expressions->auxiliary ? auxiliary : NULL,
                            expressions, &a, &b, precision, &iterations);
    else if (mode == PV)
        status = xc_mp_integrate_pv(c, &value, function, expressions->auxiliary ? auxiliary : NULL,
                                    expressions, &a, &b, &pole, precision);
    else if (mode == INFINITY_PV)
        status = xc_mp_integrate_infinity_pv(c, &value, function, expressions, precision);
    else if (bf_is_finite(&a) && bf_is_finite(&b))
        status = xc_mp_integrate(c, &value, function, expressions, &a, &b, precision);
    else if (bf_is_finite(&a) && b.expn == BF_EXP_INF && !b.sign)
        status = xc_mp_integrate_infinite(c, &value, function, expressions, &a, 1, precision);
    else if (a.expn == BF_EXP_INF && a.sign && bf_is_finite(&b))
        status = xc_mp_integrate_infinite(c, &value, function, expressions, &b, -1, precision);
    else if (a.expn == BF_EXP_INF && a.sign && b.expn == BF_EXP_INF && !b.sign)
        status = xc_mp_integrate_infinite(c, &value, function, expressions, &a, 0, precision);
    else
        goto invalid;
    code = (status & ~BF_ST_INEXACT) || !bf_is_finite(&value) ? 4 : 0;
    if (code) {
        fprintf(stderr, "Calculation failed: status=%u.\n", (unsigned)status);
    } else {
        size_t length;
        unsigned digits = (unsigned)(((uint64_t)bits * 30103 + 99999) / 100000) + 2;
        char *decimal = bf_ftoa(&length, &value, 10, digits, BF_RNDN | BF_FTOA_FORMAT_FIXED);
        if (!decimal) {
            code = 4;
            goto done;
        }
        printf(
            "{\"value\":\"%s\",\"guarantee\":\"estimate\",\"precision_bits\":%lu,\"iterations\":%u,"
            "\"function_evaluations\":%llu,\"quadrature_calls\":%llu}\n",
            decimal, bits, iterations, (unsigned long long)c->function_evaluations,
            (unsigned long long)c->quadrature_calls);
        bf_free(&c->bf, decimal);
    }
    goto done;
invalid:
    fputs("Invalid bounds or numeric argument.\n", stderr);
done:
    bf_delete(&a);
    bf_delete(&b);
    bf_delete(&pole);
    bf_delete(&value);
    return code;
}

int xc_calculus_command(int argc, char **argv) {
    request query;
    int code = parse_request(argc, argv, &query);
    if (code)
        return code;

    xc_mp_context c;
    xc_mp_init(&c);
    c.accuracy = query.accuracy;
    expression_pair expressions = {0};
    size_t offset;
    expressions.function = xc_expression_create(&c, argv[2], &offset);
    if (!expressions.function) {
        fprintf(stderr, "Invalid expression at byte %zu.\n", offset);
        code = 2;
    } else if (query.auxiliary &&
               !(expressions.auxiliary = xc_expression_create(&c, query.auxiliary, &offset))) {
        fprintf(stderr, "Invalid auxiliary expression at byte %zu.\n", offset);
        code = 2;
    } else if (query.certified) {
        code = solve_enclosed(&c, &query, argv, expressions.function);
    } else {
        code = solve_estimate(&c, &query, argv, &expressions);
    }
    xc_expression_destroy(expressions.auxiliary);
    xc_expression_destroy(expressions.function);
    xc_mp_end(&c);
    return code;
}
