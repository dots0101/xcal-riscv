/* SPDX-License-Identifier: MIT */
#include "xc_expression_internal.h"
#include <ctype.h>
#include <stdlib.h>
#include <stdio.h>
#include <string.h>

enum { MAX_NODES = XC_EXPRESSION_MAX_NODES, MAX_DEPTH = 64 };
typedef struct {
    const char *start, *cursor;
    xc_expression *expression;
    unsigned *intern;
    size_t intern_capacity;
    unsigned depth;
    int failed;
} parser;

static uint32_t node_hash(int operation, int left, int right, const char *text, size_t length) {
    uint32_t hash = (uint32_t)operation * 0x9e3779b9u;
    hash = (hash ^ (uint32_t)(left + 1)) * 16777619u;
    hash = (hash ^ (uint32_t)(right + 1)) * 16777619u;
    for (size_t i = 0; i < length; ++i)
        hash = (hash ^ (unsigned char)text[i]) * 16777619u;
    return hash ^ (hash >> 16);
}

static int intern_grow(parser *p) {
    size_t capacity = p->intern_capacity ? 2 * p->intern_capacity : 64;
    while (capacity <= 2 * p->expression->count)
        capacity *= 2;
    unsigned *table = calloc(capacity, sizeof(*table));
    if (!table)
        return p->failed = 1;
    for (size_t i = 0; i < p->expression->count; ++i) {
        const expression_node *n = p->expression->nodes + i;
        size_t slot = node_hash(n->operation, n->left, n->right, n->literal,
                                n->literal ? strlen(n->literal) : 0) &
                      (capacity - 1);
        while (table[slot])
            slot = (slot + 1) & (capacity - 1);
        table[slot] = (unsigned)i + 1;
    }
    free(p->intern);
    p->intern = table;
    p->intern_capacity = capacity;
    return 0;
}

static void spaces(parser *p) {
    while (isspace((unsigned char)*p->cursor))
        ++p->cursor;
}
static int integer_literal(const xc_expression *e, int index, int *value) {
    int sign = 1;
    if (e->nodes[index].operation == EX_NEGATE) {
        sign = -1;
        index = e->nodes[index].left;
    }
    const expression_node *n = e->nodes + index;
    if (n->operation != EX_NUMBER)
        return 0;
    const char *digits = n->literal;
    if (*digits == '-') {
        sign = -sign;
        ++digits;
    }
    unsigned number = 0;
    for (const char *p = digits; *p; ++p) {
        if (*p < '0' || *p > '9' || number > (INT32_MAX - (unsigned)(*p - '0')) / 10)
            return 0;
        number = 10 * number + (unsigned)(*p - '0');
    }
    *value = sign * (int)number;
    return 1;
}
enum { REAL_NEGATIVE = 1, REAL_ZERO = 2, REAL_POSITIVE = 4, REAL_ANY = 7 };
static unsigned negate_signs(unsigned signs) {
    return ((signs & REAL_NEGATIVE) << 2) | (signs & REAL_ZERO) | ((signs & REAL_POSITIVE) >> 2);
}
/* A structural real-domain certificate, independent of integration bounds.
 * Unproved children remain unproved even in 0*f or f-f: algebraic cancellation
 * must not conceal a pole or an undefined logarithm. */
static unsigned real_signs(const xc_expression *e, const expression_node *n) {
    unsigned a = n->left < 0 ? 0 : e->nodes[n->left].real_signs;
    unsigned b = n->right < 0 ? 0 : e->nodes[n->right].real_signs;
    if (n->operation == EX_NUMBER) {
        for (const char *s = n->literal; *s && *s != 'e' && *s != 'E'; ++s)
            if (*s >= '1' && *s <= '9')
                return n->literal[0] == '-' ? REAL_NEGATIVE : REAL_POSITIVE;
        return REAL_ZERO;
    }
    if (n->operation == EX_X)
        return REAL_ANY;
    if (n->operation == EX_PI || n->operation == EX_E || n->operation == EX_GAMMA)
        return REAL_POSITIVE;
    if (!a || (n->right >= 0 && !b))
        return 0;
    switch (n->operation) {
    case EX_NEGATE:
        return negate_signs(a);
    case XCMP_SUB:
        b = negate_signs(b);
        /* fall through */
    case XCMP_ADD:
        if (a == REAL_ZERO)
            return b;
        if (b == REAL_ZERO)
            return a;
        if (!((a | b) & REAL_NEGATIVE))
            return a == REAL_POSITIVE || b == REAL_POSITIVE ? REAL_POSITIVE
                                                            : REAL_ZERO | REAL_POSITIVE;
        if (!((a | b) & REAL_POSITIVE))
            return a == REAL_NEGATIVE || b == REAL_NEGATIVE ? REAL_NEGATIVE
                                                            : REAL_ZERO | REAL_NEGATIVE;
        return REAL_ANY;
    case XCMP_DIV:
        if (b & REAL_ZERO)
            return 0;
        /* fall through */
    case XCMP_MUL: {
        if (n->operation == XCMP_MUL && n->left == n->right)
            return (a & REAL_ZERO) | ((a & ~REAL_ZERO) ? REAL_POSITIVE : 0);
        unsigned signs = (a | b) & REAL_ZERO;
        if (((a & REAL_POSITIVE) && (b & REAL_POSITIVE)) ||
            ((a & REAL_NEGATIVE) && (b & REAL_NEGATIVE)))
            signs |= REAL_POSITIVE;
        if (((a & REAL_POSITIVE) && (b & REAL_NEGATIVE)) ||
            ((a & REAL_NEGATIVE) && (b & REAL_POSITIVE)))
            signs |= REAL_NEGATIVE;
        return signs;
    }
    case XCMP_POW: {
        int exponent;
        if (integer_literal(e, n->right, &exponent)) {
            if (exponent < 0 && (a & REAL_ZERO))
                return 0;
            if (!exponent)
                return REAL_POSITIVE;
            return exponent % 2 ? a : (a & REAL_ZERO) | ((a & ~REAL_ZERO) ? REAL_POSITIVE : 0);
        }
        return a == REAL_POSITIVE ? REAL_POSITIVE : 0;
    }
    case XCMP_EXP:
    case XCMP_EXP2:
    case XCMP_COSH:
    case XCMP_SECH:
        return REAL_POSITIVE;
    case XCMP_LOG:
    case XCMP_LOG2:
    case XCMP_LOG10:
        return a == REAL_POSITIVE ? REAL_ANY : 0;
    case XCMP_SQRT:
        return a & REAL_NEGATIVE ? 0 : a;
    case EX_ABS:
        return (a & REAL_ZERO) | ((a & ~REAL_ZERO) ? REAL_POSITIVE : 0);
    case XCMP_SIN:
    case XCMP_COS:
    case XCMP_ATAN:
    case XCMP_SINH:
    case XCMP_TANH:
    case XCMP_ASINH:
    case XCMP_EXPM1:
    case EX_CBRT:
    case EX_SINC:
    case EX_EXPREL:
    case EX_ERF:
        return REAL_ANY;
    default:
        return 0;
    }
}
static int node(parser *p, int operation, int left, int right, const char *literal, size_t length) {
    xc_expression *e = p->expression;
    if (p->failed)
        return -1;
    if ((operation == XCMP_ADD || operation == XCMP_MUL) && left > right) {
        int swap = left;
        left = right;
        right = swap;
    }
    if (2 * e->count >= p->intern_capacity && intern_grow(p))
        return -1;
    size_t slot = node_hash(operation, left, right, literal, length) & (p->intern_capacity - 1);
    while (p->intern[slot]) {
        unsigned index = p->intern[slot] - 1;
        const expression_node *n = e->nodes + index;
        if (n->operation == operation && n->left == left && n->right == right &&
            ((!literal && !n->literal) || (literal && n->literal && strlen(n->literal) == length &&
                                           !memcmp(literal, n->literal, length))))
            return (int)index;
        slot = (slot + 1) & (p->intern_capacity - 1);
    }
    if (e->count == MAX_NODES) {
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
    else if (operation == XCMP_POW && da >= 0) {
        int exponent;
        if (integer_literal(e, right, &exponent) && exponent >= 0)
            n->degree = !da || !exponent ? 0
                        : exponent > 256 || da > 256 || (int64_t)da * exponent > 256
                            ? 257
                            : da * exponent;
    }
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
    n->real_signs = real_signs(e, n);
    p->intern[slot] = (unsigned)e->count + 1;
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
    free(p.intern);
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
    xc_expression_destroy(e->primitive);
    xc_expression_destroy(e->primitive_domain);
    free(e->point_values);
    free(e->nodes);
    free(e);
}
/* Copy a DAG once in topological order. Repeated subexpressions retain one
 * node, including after substitution; recursion would revisit shared trees. */
static int endpoint_log(const xc_expression *source, const expression_node *n, int right) {
    if (n->operation != XCMP_LOG)
        return 0;
    const expression_node *a = source->nodes + n->left;
    if (!right)
        return a->operation == EX_X;
    int one;
    return a->operation == XCMP_SUB && integer_literal(source, a->left, &one) && one == 1 &&
           source->nodes[a->right].operation == EX_X;
}

int xc_expression_endpoint_log(const xc_expression *source) {
    for (size_t i = 0; i < source->count; ++i)
        if (endpoint_log(source, source->nodes + i, 0) ||
            endpoint_log(source, source->nodes + i, 1))
            return 1;
    return 0;
}

static int copy_expression(parser *p, const xc_expression *source, int variable, int logarithm,
                           int right) {
    if (p->failed)
        return -1;
    int *map = malloc(source->count * sizeof(*map));
    if (!map) {
        p->failed = 1;
        return -1;
    }
    for (size_t i = 0; i < source->count && !p->failed; ++i) {
        const expression_node *n = source->nodes + i;
        map[i] = logarithm >= 0 && endpoint_log(source, n, right) ? logarithm
                 : n->operation == EX_X && variable >= 0
                     ? variable
                     : node(p, n->operation, n->left < 0 ? -1 : map[n->left],
                            n->right < 0 ? -1 : map[n->right], n->literal,
                            n->literal ? strlen(n->literal) : 0);
    }
    int result = p->failed ? -1 : map[source->count - 1];
    free(map);
    return result;
}

static int integer_node(parser *p, int value) {
    char text[24];
    int length = snprintf(text, sizeof(text), "%d", value);
    return node(p, EX_NUMBER, -1, -1, text, (size_t)length);
}
static int unary_node(parser *p, int operation, int a) {
    if (!p->failed && a >= 0 && operation == EX_NEGATE) {
        int integer;
        if (p->expression->nodes[a].operation == EX_NEGATE)
            return p->expression->nodes[a].left;
        if (integer_literal(p->expression, a, &integer) && integer != INT32_MIN)
            return integer_node(p, -integer);
    }
    return node(p, operation, a, -1, NULL, 0);
}
static int binary_node(parser *p, int operation, int a, int b) {
    if (!p->failed && a >= 0 && b >= 0) {
        int av = 0, bv = 0;
        int ai = integer_literal(p->expression, a, &av);
        int bi = integer_literal(p->expression, b, &bv);
        if (ai && bi) {
            int64_t value = operation == XCMP_ADD   ? (int64_t)av + bv
                            : operation == XCMP_SUB ? (int64_t)av - bv
                            : operation == XCMP_MUL ? (int64_t)av * bv
                            : operation == XCMP_DIV && bv && (int64_t)av % bv == 0
                                ? (int64_t)av / bv
                                : (int64_t)INT32_MAX + 1;
            if (value >= INT32_MIN && value <= INT32_MAX)
                return integer_node(p, (int)value);
        }
        if ((operation == XCMP_ADD && ai && !av) || (operation == XCMP_MUL && ai && av == 1))
            return b;
        if (((operation == XCMP_ADD || operation == XCMP_SUB) && bi && !bv) ||
            ((operation == XCMP_MUL || operation == XCMP_DIV || operation == XCMP_POW) && bi &&
             bv == 1))
            return a;
        if (operation == XCMP_MUL && ((ai && !av && p->expression->nodes[b].real_signs) ||
                                      (bi && !bv && p->expression->nodes[a].real_signs)))
            return integer_node(p, 0);
    }
    return node(p, operation, a, b, NULL, 0);
}

/* Keep only ancestors of root. Failed transformation candidates must not
 * leave unused operations (including divisions) in the evaluation stream. */
static xc_expression *reachable_expression(const xc_expression *source, int root) {
    unsigned char *used = calloc(source->count, 1);
    int *map = malloc(source->count * sizeof(*map));
    xc_expression *e = calloc(1, sizeof(*e));
    if (!used || !map || !e) {
        free(used);
        free(map);
        free(e);
        return NULL;
    }
    e->owner = source->owner;
    parser p = {.expression = e};
    used[root] = 1;
    for (size_t i = (size_t)root + 1; i-- > 0;)
        if (used[i]) {
            const expression_node *n = source->nodes + i;
            if (n->left >= 0)
                used[n->left] = 1;
            if (n->right >= 0)
                used[n->right] = 1;
        }
    for (size_t i = 0; i <= (size_t)root && !p.failed; ++i)
        if (used[i]) {
            const expression_node *n = source->nodes + i;
            map[i] = node(&p, n->operation, n->left < 0 ? -1 : map[n->left],
                          n->right < 0 ? -1 : map[n->right], n->literal,
                          n->literal ? strlen(n->literal) : 0);
        }
    free(used);
    free(map);
    free(p.intern);
    if (p.failed) {
        xc_expression_destroy(e);
        return NULL;
    }
    return e;
}

static int affine_power_primitive(parser *p, int argument, int slope, int power) {
    if (slope < 0 || power == INT32_MAX)
        return -1;
    int numerator, denominator = slope;
    if (power == -1)
        numerator = unary_node(p, XCMP_LOG, unary_node(p, EX_ABS, argument));
    else {
        int next = integer_node(p, power + 1);
        numerator = binary_node(p, XCMP_POW, argument, next);
        denominator = binary_node(p, XCMP_MUL, slope, next);
    }
    return binary_node(p, XCMP_DIV, numerator, denominator);
}

/* I_n(u)=u*log(u)^n-n*I_(n-1)(u), I_0(u)=u. Every term u*log(u)^n
 * tends to zero as u->0+, so the endpoint operation retains that limit. */
static int logarithm_primitive(parser *p, int argument, int slope, int power) {
    if (slope < 0 || power < 1 || power > 256)
        return -1;
    int result = argument;
    for (int k = 1; k <= power && !p->failed; ++k) {
        int n = integer_node(p, k);
        result = binary_node(p, XCMP_SUB, binary_node(p, EX_XLOG_POWER, argument, n),
                             binary_node(p, XCMP_MUL, n, result));
    }
    return binary_node(p, XCMP_DIV, result, slope);
}

static int scaled_logarithm_primitive(parser *p, const xc_expression *source, int root,
                                      const int *map, const int *slope, int power) {
    if (power < 1 || power > 256)
        return -1;
    int factor = integer_node(p, 1);
    while (!p->failed) {
        const expression_node *n = source->nodes + root;
        if (n->operation == EX_NEGATE) {
            factor = unary_node(p, EX_NEGATE, factor);
            root = n->left;
        } else if (n->operation == XCMP_MUL && source->nodes[n->left].constant) {
            factor = binary_node(p, XCMP_MUL, factor, map[n->left]);
            root = n->right;
        } else if ((n->operation == XCMP_MUL || n->operation == XCMP_DIV) &&
                   source->nodes[n->right].constant) {
            factor = binary_node(p, n->operation, factor, map[n->right]);
            root = n->left;
        } else if (n->operation == XCMP_LOG) {
            int primitive = logarithm_primitive(p, map[n->left], slope[n->left], power);
            return primitive < 0
                       ? -1
                       : binary_node(p, XCMP_MUL, primitive,
                                     binary_node(p, XCMP_POW, factor, integer_node(p, power)));
        } else
            break;
    }
    return -1;
}

/* With t=tanh(u), sech^(2k)(u) du=(1-t*t)^(k-1) dt. Integration
 * by parts gives I_2k=[t*sech^(2k-2)+(2k-2)*I_(2k-2)]/(2k-1).
 * This recurrence applies to every affine argument and even power. */
static int sech_primitive(parser *p, int argument, int slope, int power) {
    if (slope < 0 || power < 2 || power > 2 * MAX_NODES || power % 2)
        return -1;
    int t = unary_node(p, XCMP_TANH, argument);
    int result = t;
    if (power > 2) {
        int one = integer_node(p, 1);
        int square = binary_node(p, XCMP_SUB, one, binary_node(p, XCMP_MUL, t, t));
        int product = t;
        for (int k = 4; k <= power && !p->failed; k += 2) {
            product = binary_node(p, XCMP_MUL, product, square);
            int prior = binary_node(p, XCMP_MUL, integer_node(p, k - 2), result);
            result = binary_node(p, XCMP_DIV, binary_node(p, XCMP_ADD, product, prior),
                                 integer_node(p, k - 1));
        }
    }
    return binary_node(p, XCMP_DIV, result, slope);
}

/* Extract coefficients from expanded or factored degree-two DAGs. */
static int quadratic_coefficients(parser *p, const xc_expression *source, int root, const int *map,
                                  int result[3]) {
    if (source->nodes[root].degree != 2)
        return 0;
    int (*coefficients)[3] = malloc(((size_t)root + 1) * sizeof(*coefficients));
    if (!coefficients)
        return 0;
    int zero = integer_node(p, 0), one = integer_node(p, 1);
    for (int i = 0; i <= root && !p->failed; ++i) {
        const expression_node *n = source->nodes + i;
        int *c = coefficients[i];
        c[0] = c[1] = c[2] = zero;
        if (n->degree < 0 || n->degree > 2)
            continue;
        if (n->constant)
            c[0] = map[i];
        else if (n->operation == EX_X)
            c[1] = one;
        else {
            int *a = coefficients[n->left];
            int *b = n->right < 0 ? NULL : coefficients[n->right];
            if (n->operation == EX_NEGATE || n->operation == XCMP_ADD || n->operation == XCMP_SUB ||
                n->operation == XCMP_DIV) {
                for (int j = 0; j <= n->degree; ++j)
                    c[j] = n->operation == EX_NEGATE
                               ? unary_node(p, EX_NEGATE, a[j])
                               : binary_node(p, n->operation, a[j],
                                             n->operation == XCMP_DIV ? b[0] : b[j]);
            } else if (n->operation == XCMP_MUL || n->operation == XCMP_POW) {
                int power = 0;
                if (n->operation == XCMP_POW) {
                    integer_literal(source, n->right, &power);
                    if (power == 1) {
                        for (int j = 0; j < 3; ++j)
                            c[j] = a[j];
                        continue;
                    }
                    if (power != 2) {
                        c[0] = power == 0 ? one : binary_node(p, XCMP_POW, a[0], map[n->right]);
                        continue;
                    }
                    b = a; // A nonconstant polynomial power of degree 2 is a square.
                }
                for (int j = 0; j <= n->degree; ++j)
                    for (int k = 0; k <= j; ++k)
                        if (a[k] != zero && b[j - k] != zero) {
                            int term = binary_node(p, XCMP_MUL, a[k], b[j - k]);
                            c[j] = c[j] == zero ? term : binary_node(p, XCMP_ADD, c[j], term);
                        }
            }
        }
    }
    for (int j = 0; j < 3 && !p->failed; ++j)
        result[j] = coefficients[root][j];
    free(coefficients);
    return !p->failed;
}

/* Preserve a*u(x)^2+c when u is affine. The invariant while descending is
 * original = factor*current + offset. This avoids expanding a small positive
 * constant into large coefficients and recovering it by cancellation. */
static int affine_square(parser *p, const xc_expression *source, int root, const int *map,
                         const int *slope, int form[4]) {
    int factor = integer_node(p, 1), offset = integer_node(p, 0);
    while (!p->failed) {
        const expression_node *n = source->nodes + root;
        int power;
        int argument =
            n->operation == XCMP_POW && integer_literal(source, n->right, &power) && power == 2
                ? n->left
            : n->operation == XCMP_MUL && n->left == n->right ? n->left
                                                              : -1;
        if (argument >= 0 && slope[argument] >= 0) {
            form[0] = factor;
            form[1] = offset;
            form[2] = map[argument];
            form[3] = slope[argument];
            return 1;
        }
        if (n->operation == EX_NEGATE) {
            factor = unary_node(p, EX_NEGATE, factor);
            root = n->left;
            continue;
        }
        if (n->left < 0 || n->right < 0)
            break;
        int ac = source->nodes[n->left].constant;
        int bc = source->nodes[n->right].constant;
        if (ac == bc)
            break;
        int constant = map[ac ? n->left : n->right];
        if (n->operation == XCMP_ADD || n->operation == XCMP_SUB) {
            int term = binary_node(p, XCMP_MUL, factor, constant);
            offset =
                binary_node(p, n->operation == XCMP_SUB && bc ? XCMP_SUB : XCMP_ADD, offset, term);
            if (n->operation == XCMP_SUB && ac)
                factor = unary_node(p, EX_NEGATE, factor);
        } else if (n->operation == XCMP_MUL || (n->operation == XCMP_DIV && bc))
            factor = binary_node(p, n->operation, factor, constant);
        else
            break;
        root = ac ? n->right : n->left;
    }
    return 0;
}

/* For q=a*x*x+b*x+c and D=4*a*c-b*b>0,
 * d[2*atan((2*a*x+b)/sqrt(D))/sqrt(D)]/dx = 1/q.
 * A nonpositive D makes the endpoint evaluation reject this candidate. */
static int quadratic_primitive(parser *p, const xc_expression *source, int root, const int *map,
                               const int *slope, int *normalized) {
    int form[4];
    if (affine_square(p, source, root, map, slope, form)) {
        int scale = unary_node(p, XCMP_SQRT, binary_node(p, XCMP_DIV, form[0], form[1]));
        int argument = binary_node(p, XCMP_MUL, scale, form[2]);
        int denominator =
            binary_node(p, XCMP_MUL, form[1], binary_node(p, XCMP_MUL, scale, form[3]));
        *normalized = map[root];
        return binary_node(p, XCMP_DIV, unary_node(p, XCMP_ATAN, argument), denominator);
    }
    int c[3];
    if (!quadratic_coefficients(p, source, root, map, c))
        return -1;
    int two = integer_node(p, 2), result = -1;
    if (!p->failed) {
        int delta = binary_node(
            p, XCMP_SUB,
            binary_node(p, XCMP_MUL, integer_node(p, 4), binary_node(p, XCMP_MUL, c[2], c[0])),
            binary_node(p, XCMP_MUL, c[1], c[1]));
        int scale = unary_node(p, XCMP_SQRT, delta);
        int variable = node(p, EX_X, -1, -1, NULL, 0);
        /* q = a*(x+b/(2a))^2 + D/(4a). Unlike an expanded interval
         * expression, this retains the square's nonnegativity. Checking
         * this equivalent expression proves the original denominator's
         * domain; a=0 or uncertain D safely declines the primitive. */
        int shift = binary_node(p, XCMP_DIV, c[1], binary_node(p, XCMP_MUL, two, c[2]));
        int square = binary_node(p, XCMP_POW, binary_node(p, XCMP_ADD, variable, shift), two);
        *normalized = binary_node(
            p, XCMP_ADD, binary_node(p, XCMP_MUL, c[2], square),
            binary_node(p, XCMP_DIV, delta, binary_node(p, XCMP_MUL, integer_node(p, 4), c[2])));
        int argument = binary_node(
            p, XCMP_ADD, binary_node(p, XCMP_MUL, two, binary_node(p, XCMP_MUL, c[2], variable)),
            c[1]);
        result = binary_node(
            p, XCMP_DIV,
            binary_node(p, XCMP_MUL, two,
                        unary_node(p, XCMP_ATAN, binary_node(p, XCMP_DIV, argument, scale))),
            scale);
    }
    return result;
}

/* Complete the square for every exp(a*x*x+b*x+c) with a<0. The sqrt
 * domain enforces a<0; other quadratics retain the general integrator. */
static int gaussian_primitive(parser *p, const xc_expression *source, int root, const int *map,
                              const int *slope) {
    int form[4];
    if (affine_square(p, source, root, map, slope, form)) {
        int scale = unary_node(p, XCMP_SQRT, unary_node(p, EX_NEGATE, form[0]));
        int argument = binary_node(p, XCMP_MUL, scale, form[2]);
        int pi = node(p, EX_PI, -1, -1, NULL, 0);
        int factor = binary_node(p, XCMP_MUL, unary_node(p, XCMP_SQRT, pi),
                                 unary_node(p, XCMP_EXP, form[1]));
        int denominator =
            binary_node(p, XCMP_MUL, integer_node(p, 2), binary_node(p, XCMP_MUL, scale, form[3]));
        return binary_node(p, XCMP_MUL, binary_node(p, XCMP_DIV, factor, denominator),
                           unary_node(p, EX_ERF, argument));
    }
    int c[3];
    if (!quadratic_coefficients(p, source, root, map, c))
        return -1;
    int two = integer_node(p, 2), four = integer_node(p, 4);
    int scale = unary_node(p, XCMP_SQRT, unary_node(p, EX_NEGATE, c[2]));
    int shift = binary_node(p, XCMP_DIV, c[1], binary_node(p, XCMP_MUL, two, c[2]));
    int constant = binary_node(p, XCMP_SUB, c[0],
                               binary_node(p, XCMP_DIV, binary_node(p, XCMP_MUL, c[1], c[1]),
                                           binary_node(p, XCMP_MUL, four, c[2])));
    int pi = node(p, EX_PI, -1, -1, NULL, 0);
    int factor = binary_node(
        p, XCMP_DIV,
        binary_node(p, XCMP_MUL, unary_node(p, XCMP_SQRT, pi), unary_node(p, XCMP_EXP, constant)),
        binary_node(p, XCMP_MUL, two, scale));
    int variable = node(p, EX_X, -1, -1, NULL, 0);
    int argument = binary_node(p, XCMP_MUL, scale, binary_node(p, XCMP_ADD, variable, shift));
    return binary_node(p, XCMP_MUL, factor, unary_node(p, EX_ERF, argument));
}

/* u^n*exp(v), with affine u and v. With z=(v'/u')u and c=v-z,
 * dx=dz/v' and u=z*u'/v'. This reduces the whole family to one
 * exponential moment, without constructing n nested expression nodes. */
static int exponential_moment_primitive(parser *p, const xc_expression *source, int power_root,
                                       int exp_root, const int *map, const int *slope) {
    const expression_node *exponential = source->nodes + exp_root;
    if (exponential->operation != XCMP_EXP || slope[exponential->left] < 0)
        return -1;
    const expression_node *power = source->nodes + power_root;
    int n = 1, base = power_root;
    if (power->operation == XCMP_POW) {
        if (!integer_literal(source, power->right, &n) || n < 0 || n > 4096)
            return -1;
        base = power->left;
    }
    if (slope[base] < 0)
        return -1;
    int ratio = binary_node(p, XCMP_DIV, slope[exponential->left], slope[base]);
    int z = binary_node(p, XCMP_MUL, ratio, map[base]);
    int offset = binary_node(p, XCMP_SUB, map[exponential->left], z);
    int factor = binary_node(p, XCMP_DIV, unary_node(p, XCMP_EXP, offset),
                             binary_node(p, XCMP_MUL, slope[base],
                                         binary_node(p, XCMP_POW, ratio, integer_node(p, n + 1))));
    return binary_node(p, XCMP_MUL, factor,
                       binary_node(p, EX_EXP_MOMENT, z, integer_node(p, n)));
}

xc_expression *xc_expression_primitive(xc_expression *source) {
    if (source->primitive_attempted)
        return source->primitive;
    source->primitive_attempted = 1;
    /* Polynomial integration is already exact through its finite Taylor
     * series. Reserve this pass for expressions requiring quadrature. */
    if (source->nodes[source->count - 1].degree >= 0)
        return NULL;
    xc_expression *e = calloc(1, sizeof(*e));
    int *map = malloc(4 * source->count * sizeof(*map));
    if (!e || !map) {
        free(e);
        free(map);
        return NULL;
    }
    e->owner = source->owner;
    parser p = {.expression = e};
    int *slope = map + source->count, *integral = slope + source->count;
    int *domain = integral + source->count;
    int domain_changed = 0;
    int zero = integer_node(&p, 0), one = integer_node(&p, 1);
    int variable = node(&p, EX_X, -1, -1, NULL, 0);
    for (size_t i = 0; i < source->count && !p.failed; ++i) {
        const expression_node *n = source->nodes + i;
        int a = n->left < 0 ? -1 : map[n->left];
        int b = n->right < 0 ? -1 : map[n->right];
        int da = n->left < 0 ? -1 : slope[n->left];
        int db = n->right < 0 ? -1 : slope[n->right];
        int ia = n->left < 0 ? -1 : integral[n->left];
        int ib = n->right < 0 ? -1 : integral[n->right];
        int ac = n->left >= 0 && source->nodes[n->left].constant;
        int bc = n->right >= 0 && source->nodes[n->right].constant;
        map[i] = node(&p, n->operation, a, b, n->literal, n->literal ? strlen(n->literal) : 0);
        domain[i] = node(&p, n->operation, n->left < 0 ? -1 : domain[n->left],
                         n->right < 0 ? -1 : domain[n->right], n->literal,
                         n->literal ? strlen(n->literal) : 0);
        slope[i] = n->constant ? zero : n->operation == EX_X ? one : -1;
        integral[i] = -1;
        if (n->constant)
            integral[i] = binary_node(&p, XCMP_MUL, map[i], variable);
        else if (n->operation == EX_X)
            integral[i] = affine_power_primitive(&p, variable, one, 1);
        else if (n->operation == EX_NEGATE) {
            if (da >= 0)
                slope[i] = unary_node(&p, EX_NEGATE, da);
            if (ia >= 0)
                integral[i] = unary_node(&p, EX_NEGATE, ia);
        } else if (n->operation == XCMP_ADD || n->operation == XCMP_SUB) {
            if (da >= 0 && db >= 0)
                slope[i] = binary_node(&p, n->operation, da, db);
            if (ia >= 0 && ib >= 0)
                integral[i] = binary_node(&p, n->operation, ia, ib);
        } else if (n->operation == XCMP_MUL && (ac || bc)) {
            int factor = ac ? a : b, derivative = ac ? db : da;
            int primitive = ac ? ib : ia;
            if (derivative >= 0)
                slope[i] = binary_node(&p, XCMP_MUL, factor, derivative);
            if (primitive >= 0)
                integral[i] = binary_node(&p, XCMP_MUL, factor, primitive);
        } else if (n->operation == XCMP_DIV && bc) {
            if (da >= 0)
                slope[i] = binary_node(&p, XCMP_DIV, da, b);
            if (ia >= 0)
                integral[i] = binary_node(&p, XCMP_DIV, ia, b);
        } else if (n->operation == XCMP_MUL) {
            integral[i] = exponential_moment_primitive(&p, source, n->left, n->right, map, slope);
            if (integral[i] < 0)
                integral[i] =
                    exponential_moment_primitive(&p, source, n->right, n->left, map, slope);
        } else if (n->operation == XCMP_POW) {
            int power;
            if (integer_literal(source, n->right, &power)) {
                integral[i] = affine_power_primitive(&p, a, da, power);
                if (power == 1)
                    slope[i] = da;
                const expression_node *base = source->nodes + n->left;
                if (base->operation == XCMP_SECH)
                    integral[i] = sech_primitive(&p, map[base->left], slope[base->left], power);
                else if (integral[i] < 0)
                    integral[i] =
                        scaled_logarithm_primitive(&p, source, n->left, map, slope, power);
            }
        } else if (n->operation == XCMP_DIV && ac) {
            int primitive = affine_power_primitive(&p, b, db, -1);
            if (primitive < 0) {
                int normalized = -1;
                primitive = quadratic_primitive(&p, source, n->right, map, slope, &normalized);
                if (normalized >= 0) {
                    domain[i] = binary_node(&p, XCMP_DIV, domain[n->left], normalized);
                    domain_changed = 1;
                }
            }
            const expression_node *denominator = source->nodes + n->right;
            int power;
            if (denominator->operation == XCMP_POW &&
                integer_literal(source, denominator->right, &power) && power != INT32_MIN) {
                const expression_node *base = source->nodes + denominator->left;
                primitive = base->operation == XCMP_COSH
                                ? sech_primitive(&p, map[base->left], slope[base->left], power)
                                : affine_power_primitive(&p, map[denominator->left],
                                                         slope[denominator->left], -power);
            }
            if (primitive >= 0)
                integral[i] = binary_node(&p, XCMP_MUL, a, primitive);
        } else if (n->operation == XCMP_EXP && source->nodes[n->left].degree == 2) {
            integral[i] = gaussian_primitive(&p, source, n->left, map, slope);
        } else if (da >= 0) {
            int primitive = -1;
            switch (n->operation) {
            case XCMP_EXP:
                primitive = map[i];
                break;
            case XCMP_SIN:
                primitive = unary_node(&p, EX_NEGATE, unary_node(&p, XCMP_COS, a));
                break;
            case XCMP_COS:
                primitive = unary_node(&p, XCMP_SIN, a);
                break;
            case XCMP_SINH:
                primitive = unary_node(&p, XCMP_COSH, a);
                break;
            case XCMP_COSH:
                primitive = unary_node(&p, XCMP_SINH, a);
                break;
            case XCMP_TANH:
                primitive = unary_node(&p, XCMP_LOG, unary_node(&p, XCMP_COSH, a));
                break;
            case XCMP_LOG:
                primitive = binary_node(&p, XCMP_SUB, binary_node(&p, EX_XLOG_POWER, a, one), a);
                break;
            case XCMP_SQRT:
                primitive = binary_node(&p, XCMP_DIV,
                                        binary_node(&p, XCMP_MUL, integer_node(&p, 2),
                                                    binary_node(&p, XCMP_MUL, a, map[i])),
                                        integer_node(&p, 3));
                break;
            case XCMP_ASIN:
            case XCMP_ACOS:
            case XCMP_ATAN:
            case XCMP_ASINH:
            case XCMP_ACOSH:
            case XCMP_ATANH: {
                int square = binary_node(&p, XCMP_MUL, a, a);
                int radicand =
                    n->operation == XCMP_ACOSH
                        ? binary_node(&p, XCMP_SUB, square, one)
                        : binary_node(&p,
                                      (n->operation == XCMP_ASIN || n->operation == XCMP_ACOS ||
                                       n->operation == XCMP_ATANH)
                                          ? XCMP_SUB
                                          : XCMP_ADD,
                                      one, square);
                int correction = n->operation == XCMP_ATAN || n->operation == XCMP_ATANH
                                     ? binary_node(&p, XCMP_DIV, unary_node(&p, XCMP_LOG, radicand),
                                                   integer_node(&p, 2))
                                     : unary_node(&p, XCMP_SQRT, radicand);
                primitive = binary_node(
                    &p,
                    n->operation == XCMP_ASIN || n->operation == XCMP_ATANH ? XCMP_ADD : XCMP_SUB,
                    binary_node(&p, XCMP_MUL, a, map[i]), correction);
                break;
            }
            default:
                break;
            }
            if (primitive >= 0)
                integral[i] = binary_node(&p, XCMP_DIV, primitive, da);
        }
    }
    int root = p.failed ? -1 : integral[source->count - 1];
    if (root >= 0) {
        source->primitive = reachable_expression(e, root);
        if (source->primitive && domain_changed)
            source->primitive_domain = reachable_expression(e, domain[source->count - 1]);
    }
    free(map);
    free(p.intern);
    xc_expression_destroy(e);
    return source->primitive;
}

static void expression_parities(const xc_expression *e, signed char *parity) {
    for (size_t i = 0; i < e->count; ++i) {
        const expression_node *n = e->nodes + i;
        int a = n->left < 0 ? -1 : parity[n->left];
        int b = n->right < 0 ? -1 : parity[n->right];
        int value = n->constant ? 0 : n->operation == EX_X ? 1 : -1;
        if (n->operation == XCMP_ADD || n->operation == XCMP_SUB)
            value = a == b ? a : -1;
        else if (n->operation == XCMP_MUL || n->operation == XCMP_DIV)
            value = a >= 0 && b >= 0 ? a ^ b : -1;
        else if (n->operation == XCMP_POW) {
            int exponent;
            if (a == 0 && b == 0)
                value = 0;
            else if (a >= 0 && integer_literal(e, n->right, &exponent))
                value = a && exponent % 2 != 0;
        } else if (n->left >= 0 && n->right < 0) {
            if (a == 0)
                value = 0;
            else if (a == 1) {
                switch (n->operation) {
                case EX_NEGATE:
                case EX_CBRT:
                case XCMP_SIN:
                case XCMP_TAN:
                case XCMP_ASIN:
                case XCMP_ATAN:
                case XCMP_SINH:
                case XCMP_TANH:
                case XCMP_ASINH:
                case XCMP_ATANH:
                case XCMP_CSC:
                case XCMP_COT:
                case XCMP_ACSC:
                case XCMP_CSCH:
                case XCMP_COTH:
                case XCMP_ACSCH:
                case XCMP_ACOTH:
                    value = 1;
                    break;
                case EX_ABS:
                case EX_SINC:
                case XCMP_COS:
                case XCMP_COSH:
                case XCMP_SEC:
                case XCMP_SECH:
                    value = 0;
                    break;
                default:
                    break;
                }
            }
        }
        parity[i] = (signed char)value;
    }
}
int xc_expression_parity(const xc_expression *e) {
    signed char *parity = malloc(e->count);
    if (!parity)
        return -1;
    expression_parities(e, parity);
    int result = parity[e->count - 1];
    free(parity);
    return result;
}
xc_expression *xc_expression_without_odd_terms(const xc_expression *source) {
    /* Only a finite symmetric interval may use this identity. Requiring a
     * total-real source here preserves every original domain restriction. */
    if (!source->nodes[source->count - 1].real_signs)
        return NULL;
    signed char *parity = malloc(source->count);
    int *map = malloc(2 * source->count * sizeof(*map));
    xc_expression *e = calloc(1, sizeof(*e));
    if (!parity || !map || !e) {
        free(parity);
        free(map);
        free(e);
        return NULL;
    }
    e->owner = source->owner;
    parser p = {.expression = e};
    int *filtered = map + source->count;
    expression_parities(source, parity);
    int zero = integer_node(&p, 0);
    for (size_t i = 0; i < source->count && !p.failed; ++i) {
        const expression_node *n = source->nodes + i;
        int a = n->left < 0 ? -1 : map[n->left];
        int b = n->right < 0 ? -1 : map[n->right];
        map[i] = node(&p, n->operation, a, b, n->literal, n->literal ? strlen(n->literal) : 0);
        filtered[i] = map[i];
        if (parity[i] == 1)
            filtered[i] = zero;
        else if (n->operation == XCMP_ADD || n->operation == XCMP_SUB)
            filtered[i] = binary_node(&p, n->operation, filtered[n->left], filtered[n->right]);
        else if (n->operation == EX_NEGATE)
            filtered[i] = unary_node(&p, EX_NEGATE, filtered[n->left]);
        else if ((n->operation == XCMP_MUL || n->operation == XCMP_DIV) && parity[n->right] == 0)
            filtered[i] = binary_node(&p, n->operation, filtered[n->left], b);
        else if (n->operation == XCMP_MUL && parity[n->left] == 0)
            filtered[i] = binary_node(&p, XCMP_MUL, a, filtered[n->right]);
    }
    size_t last = source->count - 1;
    xc_expression *result =
        !p.failed && map[last] != filtered[last] ? reachable_expression(e, filtered[last]) : NULL;
    free(p.intern);
    free(parity);
    free(map);
    xc_expression_destroy(e);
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
    int left = copy_expression(&p, source, -1, -1, 0);
    int variable = source->nodes[source->count - 1].constant
                       ? -1
                       : node(&p, EX_NEGATE, node(&p, EX_X, -1, -1, NULL, 0), -1, NULL, 0);
    int right = copy_expression(&p, source, variable, -1, 0);
    node(&p, XCMP_ADD, left, right, NULL, 0);
    free(p.intern);
    if (p.failed) {
        xc_expression_destroy(e);
        return NULL;
    }
    return e;
}

/* Recognize sin(x) H(cos(x)) or cos(x) H(sin(x)), including reciprocal
 * kernels. Use the DAG, not a text match. Every occurrence of the variable
 * in H must pass through the very same trigonometric substitution. */
static int trig_leaf(const xc_expression *e, int i) {
    const expression_node *n = e->nodes + i;
    if ((n->operation == XCMP_SIN || n->operation == XCMP_COS) &&
        e->nodes[n->left].operation == EX_X)
        return n->operation;
    return -1;
}

static int trig_factor(const xc_expression *e, int i, int *affine) {
    int op = trig_leaf(e, i);
    if (op >= 0)
        return op;
    const expression_node *n = e->nodes + i;
    if (n->operation != XCMP_MUL)
        return -1;
    int l = n->left, r = n->right;
    if (trig_leaf(e, r) == XCMP_SIN) {
        l = n->right;
        r = n->left;
    }
    if (trig_leaf(e, l) != XCMP_SIN || e->nodes[r].degree != 1 ||
        !e->nodes[r].real_signs)
        return -1;
    *affine = r;
    return XCMP_SIN;
}

static xc_expression *substitute_trig(const xc_expression *source, int root, int trig,
                                       int reciprocal) {
    xc_expression *part = reachable_expression(source, root);
    if (!part)
        return NULL;
    xc_expression *e = calloc(1, sizeof(*e));
    int *map = malloc(part->count * sizeof(*map));
    if (!map || !e) {
        free(map);
        free(e);
        xc_expression_destroy(part);
        return NULL;
    }
    e->owner = source->owner;
    parser p = {.expression = e};
    int last = -1, substituted = 0;
    for (size_t i = 0; i < part->count && !p.failed; ++i) {
        const expression_node *n = part->nodes + i;
        if (n->operation == EX_X)
            last = -1; /* a raw x cannot escape the substitution */
        else if (trig_leaf(part, (int)i) == trig) {
            last = node(&p, EX_X, -1, -1, NULL, 0);
            substituted = 1;
        } else {
            int a = n->left < 0 ? -1 : map[n->left];
            int b = n->right < 0 ? -1 : map[n->right];
            if ((n->left >= 0 && a < 0) || (n->right >= 0 && b < 0)) {
                p.failed = 1;
                break;
            }
            last = node(&p, n->operation, a, b, n->literal, n->literal ? strlen(n->literal) : 0);
        }
        map[i] = last;
    }
    if (!p.failed && last >= 0 && reciprocal)
        last = node(&p, XCMP_DIV, integer_node(&p, 1), last, NULL, 0);
    free(p.intern);
    free(map);
    xc_expression_destroy(part);
    /* A primitive may cross many periods. Require the stronger condition
     * that H is defined on the entire real line, including +/-1. */
    if (p.failed || !substituted || last < 0 || (size_t)last + 1 != e->count ||
        !e->nodes[last].real_signs) {
        xc_expression_destroy(e);
        return NULL;
    }
    return e;
}

int xc_expression_trig_kernel(const xc_expression *source, xc_expression **kernel,
                              xc_expression **weight) {
    *kernel = *weight = NULL;
    const expression_node *n = source->nodes + source->count - 1;
    if (n->operation != XCMP_DIV && n->operation != XCMP_MUL)
        return -1;
    int affine = -1, root = n->right;
    int op = trig_factor(source, n->left, &affine);
    if (op < 0 && n->operation == XCMP_MUL) {
        op = trig_factor(source, n->right, &affine);
        root = n->left;
    }
    if (op < 0)
        return -1;
    xc_expression *h = substitute_trig(source, root, op == XCMP_SIN ? XCMP_COS : XCMP_SIN,
                                       n->operation == XCMP_DIV);
    if (!h)
        return -1;
    if (affine >= 0) {
        if (xc_expression_parity(h) != 0 || !(*weight = reachable_expression(source, affine))) {
            xc_expression_destroy(h);
            return -1;
        }
    }
    *kernel = h;
    return op;
}

/* x=a+h*u^q, with a=0 or 1 and h=1 or 1/2. Combining the rational
 * endpoint weight with the Jacobian gives q*h^(1+p/q)*u^(p+q-1).
 * The opposite endpoint is at distance 1-h*u^q. */
xc_expression *xc_expression_weighted_piece(const xc_expression *source, int numerator,
                                            unsigned denominator, int other_numerator,
                                            unsigned other_denominator, int right, int split,
                                            int paired) {
    char power[40], distance[64], mapping[80], weight[256];
    if (denominator == 1)
        strcpy(power, "x");
    else
        snprintf(power, sizeof(power), "x^%u", denominator);
    snprintf(distance, sizeof(distance), split ? "(%s/2)" : "(%s)", power);
    snprintf(mapping, sizeof(mapping), right ? "1-%s" : "%s", distance);
    unsigned degree = (unsigned)((int64_t)numerator + denominator - 1);
    int length = snprintf(weight, sizeof(weight), "%u", denominator);
    if (degree)
        length += snprintf(weight + length, sizeof(weight) - (size_t)length, "*x^%u", degree);
    if (split)
        length += snprintf(weight + length, sizeof(weight) - (size_t)length, "*2^(-%llu/%u)",
                           (unsigned long long)degree + 1, denominator);
    if (other_numerator)
        snprintf(weight + length, sizeof(weight) - (size_t)length, "*(1-%s)^(%d/%u)", distance,
                 other_numerator, other_denominator);
    xc_expression *e = calloc(1, sizeof(*e));
    if (!e)
        return NULL;
    e->owner = source->owner;
    parser p = {.expression = e, .start = mapping, .cursor = mapping};
    int variable = source->nodes[source->count - 1].constant ? -1 : sum(&p);
    /* On 0<u<1, log(u^q/h)=q*log(u)-log(h). Retain this identity
     * symbolically: differentiating log(u^q) would introduce large inverse
     * powers that cancel only after expensive interval evaluation. */
    int logarithm = -1;
    if (xc_expression_endpoint_log(source)) {
        char text[64];
        snprintf(text, sizeof(text), split ? "%u*log(x)-log(2)" : "%u*log(x)", denominator);
        p.start = p.cursor = text;
        logarithm = sum(&p);
    }
    int function = copy_expression(&p, source, variable, logarithm, right);
    if (paired) {
        snprintf(mapping, sizeof(mapping), "1-%s", distance);
        p.start = p.cursor = mapping;
        variable = source->nodes[source->count - 1].constant ? -1 : sum(&p);
        int opposite = copy_expression(&p, source, variable, logarithm, 1);
        function = node(&p, XCMP_ADD, function, opposite, NULL, 0);
    }
    p.start = p.cursor = weight;
    int factor = sum(&p);
    node(&p, XCMP_MUL, function, factor, NULL, 0);
    free(p.intern);
    if (p.failed || *p.cursor) {
        xc_expression_destroy(e);
        return NULL;
    }
    xc_expression *result = reachable_expression(e, (int)e->count - 1);
    xc_expression_destroy(e);
    return result;
}
typedef struct {
    int numerator;
    unsigned denominator; /* zero means not representable */
} rational_weight;

static rational_weight weight_ratio(int64_t numerator, int64_t denominator) {
    if (!denominator)
        return (rational_weight){0, 0};
    if (denominator < 0) {
        numerator = -numerator;
        denominator = -denominator;
    }
    uint64_t a = numerator < 0 ? (uint64_t)-numerator : (uint64_t)numerator;
    uint64_t b = (uint64_t)denominator;
    while (b) {
        uint64_t remainder = a % b;
        a = b;
        b = remainder;
    }
    numerator /= (int64_t)a;
    denominator /= (int64_t)a;
    if (numerator < -INT32_MAX || numerator > INT32_MAX || denominator > INT32_MAX)
        return (rational_weight){0, 0};
    return (rational_weight){(int)numerator, (unsigned)denominator};
}

/* All operands fit signed 31 bits; two products and their sum fit int64_t.
 * An unrepresentable exponent declines the optimization, never rounds it. */
static rational_weight weight_operation(int operation, rational_weight a, rational_weight b) {
    if (!a.denominator || !b.denominator)
        return (rational_weight){0, 0};
    int64_t an = a.numerator, ad = a.denominator, bn = b.numerator, bd = b.denominator;
    if (operation == XCMP_ADD || operation == XCMP_SUB)
        return weight_ratio(an * bd + (operation == XCMP_ADD ? bn : -bn) * ad, ad * bd);
    if (operation == XCMP_MUL)
        return weight_ratio(an * bn, ad * bd);
    return weight_ratio(an * bd, ad * bn);
}

static rational_weight weight_literal(const char *text) {
    const char *end = text + strcspn(text, "eE"), *decimal = strchr(text, '.');
    int scale = decimal && decimal < end ? -(int)(end - decimal - 1) : 0;
    int exponent = 0, negative = 0;
    if (*end) {
        const char *digit = end + 1;
        if (*digit == '+' || *digit == '-')
            negative = *digit++ == '-';
        for (; *digit; ++digit) {
            if (exponent > 131072)
                return (rational_weight){0, 0};
            exponent = 10 * exponent + (*digit - '0');
        }
        scale += negative ? -exponent : exponent;
    }
    while (end > text && (end[-1] == '0' || end[-1] == '.')) {
        if (*--end != '.')
            ++scale;
    }
    int64_t numerator = 0, denominator = 1;
    for (; text < end; ++text) {
        if (*text == '.')
            continue;
        if (numerator > (INT32_MAX - (*text - '0')) / 10)
            return (rational_weight){0, 0};
        numerator = 10 * numerator + (*text - '0');
    }
    if (!numerator)
        return (rational_weight){0, 1};
    if (scale < -18 || scale > 9)
        return (rational_weight){0, 0};
    for (; scale < 0; ++scale)
        denominator *= 10;
    for (; scale > 0; --scale)
        numerator *= 10;
    return weight_ratio(numerator, denominator);
}

typedef struct {
    rational_weight exponent[2], number;
    int pure, needed, original, stripped;
} endpoint_node;

static int weight_product(int operation) {
    return operation == XCMP_MUL || operation == XCMP_DIV || operation == EX_NEGATE;
}

int xc_expression_endpoint_weights(const xc_expression *source, xc_expression **regular,
                                   int numerator[2], unsigned denominator[2]) {
    *regular = NULL;
    /* Polynomial expressions have no fractional endpoint branch to remove. */
    if (source->nodes[source->count - 1].degree >= 0)
        return 0;
    endpoint_node *weights = malloc(source->count * sizeof(*weights));
    if (!weights)
        return BF_ST_MEM_ERROR;
    const rational_weight zero = {0, 1}, one = {1, 1};
    for (size_t i = 0; i < source->count; ++i) {
        const expression_node *n = source->nodes + i;
        endpoint_node *w = weights + i;
        const endpoint_node *a = n->left < 0 ? NULL : weights + n->left;
        const endpoint_node *b = n->right < 0 ? NULL : weights + n->right;
        *w = (endpoint_node){.exponent = {zero, zero}, .original = -1, .stripped = -1};
        if (n->operation == EX_NUMBER)
            w->number = weight_literal(n->literal);
        else if (n->operation == EX_NEGATE) {
            w->number = a->number;
            w->number.numerator = -w->number.numerator;
        } else if (n->operation >= XCMP_ADD && n->operation <= XCMP_DIV)
            w->number = weight_operation(n->operation, a->number, b->number);
        if (n->operation == EX_X) {
            w->exponent[0] = one;
            w->pure = 1;
        } else if (w->number.denominator == 1 && w->number.numerator == 1)
            w->pure = 1;
        else if (n->operation == XCMP_SUB && a->number.denominator == 1 &&
                 a->number.numerator == 1 && source->nodes[n->right].operation == EX_X) {
            w->exponent[1] = one;
            w->pure = 1;
        } else if (weight_product(n->operation)) {
            for (unsigned k = 0; k < 2; ++k)
                w->exponent[k] =
                    n->operation == EX_NEGATE
                        ? a->exponent[k]
                        : weight_operation(n->operation == XCMP_MUL ? XCMP_ADD : XCMP_SUB,
                                           a->exponent[k], b->exponent[k]);
            w->pure = n->operation != EX_NEGATE && a->pure && b->pure;
        } else if (a && a->pure) {
            rational_weight power = {0, 0};
            if (n->operation == XCMP_SQRT)
                power = (rational_weight){1, 2};
            else if (n->operation == EX_CBRT)
                power = (rational_weight){1, 3};
            else if (n->operation == XCMP_POW)
                power = b->number;
            else if (n->operation == EX_ROOTN && b->number.denominator == 1 &&
                     b->number.numerator > 0)
                power = (rational_weight){1, (unsigned)b->number.numerator};
            if (power.denominator) {
                for (unsigned k = 0; k < 2; ++k)
                    w->exponent[k] = weight_operation(XCMP_MUL, a->exponent[k], power);
                w->pure = 1;
            }
        }
    }
    endpoint_node *root = weights + source->count - 1;
    for (unsigned k = 0; k < 2; ++k) {
        rational_weight w = root->exponent[k];
        if (!w.denominator || (int64_t)w.numerator <= -(int64_t)w.denominator ||
            (int64_t)w.numerator + w.denominator - 1 > INT32_MAX) {
            free(weights);
            return 0;
        }
        numerator[k] = w.numerator;
        denominator[k] = w.denominator;
    }
    if (denominator[0] == 1 && denominator[1] == 1) {
        free(weights);
        return 0;
    }
    /* Mark original and stripped uses separately. For x*sin(x)/sqrt(x),
     * sin's argument stays x while only the outer factors are combined.
     * Removed singular nodes must not survive as dead evaluator instructions. */
    root->needed = 2;
    for (size_t i = source->count; i-- > 0;) {
        const expression_node *n = source->nodes + i;
        endpoint_node *w = weights + i;
        if ((w->needed & 2) && !w->pure) {
            if (weight_product(n->operation)) {
                weights[n->left].needed |= 2;
                if (n->right >= 0)
                    weights[n->right].needed |= 2;
            } else
                w->needed |= 1;
        }
        if (w->needed & 1) {
            if (n->left >= 0)
                weights[n->left].needed |= 1;
            if (n->right >= 0)
                weights[n->right].needed |= 1;
        }
    }
    xc_expression *e = calloc(1, sizeof(*e));
    if (!e) {
        free(weights);
        return BF_ST_MEM_ERROR;
    }
    e->owner = source->owner;
    parser p = {.expression = e};
    for (size_t i = 0; i < source->count && !p.failed; ++i) {
        const expression_node *n = source->nodes + i;
        endpoint_node *w = weights + i;
        if (w->needed & 1)
            w->original = node(&p, n->operation, n->left < 0 ? -1 : weights[n->left].original,
                               n->right < 0 ? -1 : weights[n->right].original, n->literal,
                               n->literal ? strlen(n->literal) : 0);
        if (!(w->needed & 2))
            continue;
        if (w->pure)
            continue; /* -1 denotes the unit residual; emit no dead node. */
        if (weight_product(n->operation)) {
            int left = weights[n->left].stripped;
            int right = n->right < 0 ? -1 : weights[n->right].stripped;
            if (n->operation == XCMP_MUL && left < 0)
                w->stripped = right;
            else if ((n->operation == XCMP_MUL || n->operation == XCMP_DIV) && right < 0)
                w->stripped = left;
            else {
                if (left < 0)
                    left = node(&p, EX_NUMBER, -1, -1, "1", 1);
                w->stripped = node(&p, n->operation, left, right, NULL, 0);
            }
        } else
            w->stripped = w->original;
    }
    if (!p.failed && root->stripped < 0)
        node(&p, EX_NUMBER, -1, -1, "1", 1);
    free(p.intern);
    free(weights);
    if (p.failed) {
        xc_expression_destroy(e);
        return BF_ST_MEM_ERROR;
    }
    *regular = e;
    return 0;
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
