/* SPDX-License-Identifier: MIT */
#include "xc_expression_internal.h"
#include <ctype.h>
#include <stdlib.h>
#include <string.h>

enum { MAX_NODES = 4096, MAX_DEPTH = 64 };
typedef struct {
    const char *start, *cursor;
    xc_expression *expression;
    unsigned depth;
    int failed;
} parser;

static void spaces(parser *p) {
    while (isspace((unsigned char)*p->cursor))
        ++p->cursor;
}
static int node(parser *p, int operation, int left, int right, const char *literal, size_t length) {
    xc_expression *e = p->expression;
    if (p->failed || e->count == MAX_NODES) {
        p->failed = 1;
        return -1;
    }
    if (e->count == e->capacity) {
        size_t capacity = e->capacity ? 2 * e->capacity : 32;
        expression_node *next = realloc(e->nodes, capacity * sizeof(*next));
        if (!next) {
            p->failed = 1;
            return -1;
        }
        e->nodes = next;
        e->capacity = capacity;
    }
    expression_node *n = e->nodes + e->count;
    *n = (expression_node){.operation = operation, .left = left, .right = right};
    n->constant = operation != EX_X && (left < 0 || e->nodes[left].constant) &&
                  (right < 0 || e->nodes[right].constant);
    int da = left < 0 ? -1 : e->nodes[left].degree;
    int db = right < 0 ? -1 : e->nodes[right].degree;
    n->degree = n->constant ? 0 : operation == EX_X ? 1 : -1;
    if (operation == EX_NEGATE)
        n->degree = da;
    else if ((operation == XCMP_ADD || operation == XCMP_SUB) && da >= 0 && db >= 0)
        n->degree = da > db ? da : db;
    else if (operation == XCMP_MUL && da >= 0 && db >= 0)
        n->degree = da + db;
    else if (operation == XCMP_DIV && da >= 0 && db == 0)
        n->degree = da;
    if (n->degree > 256)
        n->degree = 257;
    if (literal) {
        n->literal = malloc(length + 1);
        if (!n->literal) {
            p->failed = 1;
            return -1;
        }
        memcpy(n->literal, literal, length);
        n->literal[length] = 0;
    }
    bf_init(&e->owner->bf, &n->value);
    return (int)e->count++;
}
static int named(const char *name, size_t length, const char *candidate) {
    return strlen(candidate) == length && !memcmp(name, candidate, length);
}
static int sum(parser *p);
static int unary(parser *p);
static int primary(parser *p) {
    spaces(p);
    if (++p->depth > MAX_DEPTH) {
        p->failed = 1;
        --p->depth;
        return -1;
    }
    int result = -1;
    if (*p->cursor == '(') {
        ++p->cursor;
        result = sum(p);
        spaces(p);
        if (*p->cursor != ')')
            p->failed = 1;
        else
            ++p->cursor;
    } else if (isdigit((unsigned char)*p->cursor) || *p->cursor == '.') {
        const char *start = p->cursor;
        unsigned digits = 0;
        while (isdigit((unsigned char)*p->cursor)) {
            ++p->cursor;
            ++digits;
        }
        if (*p->cursor == '.') {
            ++p->cursor;
            while (isdigit((unsigned char)*p->cursor)) {
                ++p->cursor;
                ++digits;
            }
        }
        if (!digits)
            p->failed = 1;
        if (*p->cursor == 'e' || *p->cursor == 'E') {
            ++p->cursor;
            if (*p->cursor == '+' || *p->cursor == '-')
                ++p->cursor;
            const char *exponent = p->cursor;
            while (isdigit((unsigned char)*p->cursor))
                ++p->cursor;
            if (p->cursor == exponent)
                p->failed = 1;
        }
        result = node(p, EX_NUMBER, -1, -1, start, (size_t)(p->cursor - start));
    } else if (isalpha((unsigned char)*p->cursor)) {
        const char *start = p->cursor;
        while (isalnum((unsigned char)*p->cursor) || *p->cursor == '_')
            ++p->cursor;
        size_t length = (size_t)(p->cursor - start);
        int operation = -1, arity = 1;
        static const char *functions[] = {
            "add",  "sub",   "mul",   "div",   "pow",   "sqrt",  "exp",   "exp2", "expm1", "log",
            "log2", "log10", "log1p", "sin",   "cos",   "tan",   "asin",  "acos", "atan",  "atan2",
            "sinh", "cosh",  "tanh",  "asinh", "acosh", "atanh", "sec",   "csc",  "cot",   "asec",
            "acsc", "acot",  "sech",  "csch",  "coth",  "asech", "acsch", "acoth"};
        if (named(start, length, "x"))
            operation = EX_X;
        else if (named(start, length, "pi"))
            operation = EX_PI;
        else if (named(start, length, "e"))
            operation = EX_E;
        else if (named(start, length, "gamma"))
            operation = EX_GAMMA;
        else if (named(start, length, "li"))
            operation = EX_LI;
        else if (named(start, length, "abs"))
            operation = EX_ABS;
        else if (named(start, length, "root"))
            operation = EX_ROOTN;
        else if (named(start, length, "cbrt"))
            operation = EX_CBRT;
        else if (named(start, length, "sinc"))
            operation = EX_SINC;
        else if (named(start, length, "exprel"))
            operation = EX_EXPREL;
        else if (named(start, length, "ln"))
            operation = XCMP_LOG;
        else
            for (size_t i = 0; i < sizeof(functions) / sizeof(*functions); ++i)
                if (named(start, length, functions[i])) {
                    operation = (int)i;
                    break;
                }
        if (operation < 0)
            p->failed = 1;
        else if (operation >= EX_X && operation <= EX_GAMMA)
            result = node(p, operation, -1, -1, NULL, 0);
        else {
            spaces(p);
            if (*p->cursor != '(')
                p->failed = 1;
            else {
                ++p->cursor;
                int left = sum(p), right = -1;
                if (operation <= XCMP_POW || operation == XCMP_ATAN2 || operation == EX_ROOTN)
                    arity = 2;
                spaces(p);
                if (arity == 2) {
                    if (*p->cursor != ',')
                        p->failed = 1;
                    else {
                        ++p->cursor;
                        right = sum(p);
                    }
                    spaces(p);
                }
                if (*p->cursor != ')')
                    p->failed = 1;
                else
                    ++p->cursor;
                result = node(p, operation, left, right, NULL, 0);
            }
        }
    } else
        p->failed = 1;
    --p->depth;
    return result;
}
static int power(parser *p) {
    int left = primary(p);
    spaces(p);
    if (!p->failed && (*p->cursor == '^' || (*p->cursor == '*' && p->cursor[1] == '*'))) {
        p->cursor += *p->cursor == '^' ? 1 : 2;
        if (++p->depth > MAX_DEPTH) {
            p->failed = 1;
            --p->depth;
            return -1;
        }
        int right = unary(p);
        --p->depth;
        left = node(p, XCMP_POW, left, right, NULL, 0);
    }
    return left;
}
static int unary(parser *p) {
    spaces(p);
    if (*p->cursor == '+' || *p->cursor == '-') {
        char sign = *p->cursor++;
        if (++p->depth > MAX_DEPTH) {
            p->failed = 1;
            --p->depth;
            return -1;
        }
        int value = unary(p);
        --p->depth;
        return sign == '-' ? node(p, EX_NEGATE, value, -1, NULL, 0) : value;
    }
    return power(p);
}
static int product(parser *p) {
    int left = unary(p);
    spaces(p);
    while (!p->failed && (*p->cursor == '*' || *p->cursor == '/')) {
        int operation = *p->cursor++ == '*' ? XCMP_MUL : XCMP_DIV;
        int right = unary(p);
        left = node(p, operation, left, right, NULL, 0);
        spaces(p);
    }
    return left;
}
static int sum(parser *p) {
    int left = product(p);
    spaces(p);
    while (!p->failed && (*p->cursor == '+' || *p->cursor == '-')) {
        int operation = *p->cursor++ == '+' ? XCMP_ADD : XCMP_SUB;
        int right = product(p);
        left = node(p, operation, left, right, NULL, 0);
        spaces(p);
    }
    return left;
}
xc_expression *xc_expression_create(xc_mp_context *owner, const char *text, size_t *error_offset) {
    if (error_offset)
        *error_offset = 0;
    if (!owner || !text || strlen(text) > 65536)
        return NULL;
    xc_expression *e = calloc(1, sizeof(*e));
    if (!e)
        return NULL;
    e->owner = owner;
    parser p = {.start = text, .cursor = text, .expression = e};
    int result = sum(&p);
    spaces(&p);
    if (p.failed || *p.cursor || result < 0 || (size_t)result + 1 != e->count) {
        if (error_offset)
            *error_offset = (size_t)(p.cursor - text);
        xc_expression_destroy(e);
        return NULL;
    }
    return e;
}
void xc_expression_destroy(xc_expression *e) {
    if (!e)
        return;
    for (size_t i = 0; i < e->count; ++i) {
        bf_delete(&e->nodes[i].value);
        free(e->nodes[i].literal);
        if (e->point_values)
            xc_mp_interval_clear(e->point_values + i);
    }
    xc_expression_analytic_clear(e);
    xc_expression_point_clear(e);
    free(e->point_values);
    free(e->nodes);
    free(e);
}
static int copy_expression_node(parser *p, const xc_expression *source, int index, int reflected) {
    if (p->failed)
        return -1;
    const expression_node *n = source->nodes + index;
    int left = n->left < 0 ? -1 : copy_expression_node(p, source, n->left, reflected);
    int right = n->right < 0 ? -1 : copy_expression_node(p, source, n->right, reflected);
    int result =
        node(p, n->operation, left, right, n->literal, n->literal ? strlen(n->literal) : 0);
    if (reflected && n->operation == EX_X)
        result = node(p, EX_NEGATE, result, -1, NULL, 0);
    return result;
}
xc_expression *xc_expression_symmetric_pair(const xc_expression *source) {
    if (!source)
        return NULL;
    xc_expression *e = calloc(1, sizeof(*e));
    if (!e)
        return NULL;
    e->owner = source->owner;
    parser p = {.expression = e};
    int left = copy_expression_node(&p, source, (int)source->count - 1, 0);
    int right = copy_expression_node(&p, source, (int)source->count - 1, 1);
    node(&p, XCMP_ADD, left, right, NULL, 0);
    if (p.failed) {
        xc_expression_destroy(e);
        return NULL;
    }
    return e;
}
int xc_expression_eval(xc_mp_context *context, bf_t *result, const bf_t *x, limb_t precision,
                       void *opaque) {
    xc_expression *e = opaque;
    const int fatal = BF_ST_INVALID_OP | BF_ST_DIVIDE_ZERO | BF_ST_OVERFLOW | BF_ST_MEM_ERROR |
                      XC_MP_NO_CONVERGENCE;
    if (!e || context != e->owner || !result || !x || precision < BF_PREC_MIN ||
        precision > BF_PREC_MAX - 128)
        return BF_ST_INVALID_OP;
    int status = 0;
    for (size_t i = 0; i < e->count; ++i) {
        expression_node *n = e->nodes + i;
        bf_t *a = n->left < 0 ? NULL : &e->nodes[n->left].value;
        bf_t *b = n->right < 0 ? NULL : &e->nodes[n->right].value;
        if (n->operation == EX_NUMBER) {
            if (n->cached_precision != precision) {
                const char *end;
                n->cached_precision = 0;
                status |= bf_atof(&n->value, n->literal, &end, 10, precision, BF_RNDN);
                if (*end)
                    status |= BF_ST_INVALID_OP;
                if (!(status & fatal) && bf_is_finite(&n->value))
                    n->cached_precision = precision;
            }
        } else if (n->operation == EX_X)
            status |= bf_set(&n->value, x);
        else if (n->operation == EX_NEGATE) {
            status |= bf_set(&n->value, a);
            bf_neg(&n->value);
        } else if (n->operation == EX_PI)
            status |= bf_const_pi(&n->value, precision, BF_RNDN);
        else if (n->operation == EX_E) {
            status |= bf_set_ui(&n->value, 1);
            status |= bf_exp(&n->value, &n->value, precision, BF_RNDN);
        } else if (n->operation == EX_GAMMA)
            status |= xc_mp_gamma(context, &n->value, precision);
        else if (n->operation == EX_LI)
            status |= xc_mp_li(context, &n->value, a, precision);
        else if (n->operation == EX_ABS) {
            status |= bf_set(&n->value, a);
            n->value.sign = 0;
        } else if (n->operation == EX_CBRT)
            status |= xc_mp_rootn(context, &n->value, a, 3, precision);
        else if (n->operation == EX_ROOTN) {
            int degree;
            bf_t integer;
            bf_init(&context->bf, &integer);
            int converted = bf_get_int32(&degree, b, 0);
            bf_set_si(&integer, degree);
            if (converted || bf_cmp(b, &integer) != 0)
                status |= BF_ST_INVALID_OP;
            else
                status |= xc_mp_rootn(context, &n->value, a, degree, precision);
            bf_delete(&integer);
        } else if (n->operation == EX_SINC || n->operation == EX_EXPREL) {
            if (bf_is_zero(a))
                status |= bf_set_ui(&n->value, 1);
            else {
                status |= xc_mp_eval(context, n->operation == EX_SINC ? XCMP_SIN : XCMP_EXPM1,
                                     &n->value, a, NULL, precision + 32);
                status |= bf_div(&n->value, &n->value, a, precision, BF_RNDN);
            }
        } else
            status |= xc_mp_eval(context, (xc_mp_op)n->operation, &n->value, a, b, precision);
        if ((status & fatal) || !bf_is_finite(&n->value)) {
            bf_set_nan(result);
            return status | BF_ST_INVALID_OP;
        }
    }
    return status | bf_set(result, &e->nodes[e->count - 1].value);
}
