/* SPDX-License-Identifier: MIT
 * Public-API example: enclosed heat-source integrals -> sparse solve -> bound
 * on the combined numerical error. No repository-private numerical code.
 * -u''=q(x), u(0)=u(1)=0; interior finite-volume rows use A=tridiag(-1,2,-1),
 * b_i=h*integral[(i-1/2)h,(i+1/2)h] q(x) dx, i=1..2^k-1.
 */
#include <xc_expression.h>
#include <xc_verify.h>
#include <errno.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>

static int run(int argc, char **argv) {
    char *end = NULL;
    errno = 0;
    unsigned long parsed = argc > 1 ? strtoul(argv[1], &end, 10) : 5;
    if (argc > 3 || errno || (argc > 1 && (!argv[1][0] || *end)) || parsed < 3 || parsed > 12)
        return 2;
    unsigned k = (unsigned)parsed;
    const char *source = argc > 2 ? argv[2] : "exp(-x*x)";
    size_t n = ((size_t)1 << k) - 1, nnz = 3 * n - 2, work_count = 8 * n + nnz;
    size_t *row = malloc((n + 1) * sizeof(*row)), *column = malloc(nnz * sizeof(*column));
    double *value = malloc(nnz * sizeof(*value)), *b = malloc(n * sizeof(*b)),
           *x = calloc(n, sizeof(*x)), *workspace = malloc(work_count * sizeof(*workspace));
    if (!row || !column || !value || !b || !x || !workspace) {
        free(row);
        free(column);
        free(value);
        free(b);
        free(x);
        free(workspace);
        return 3;
    }
    xc_mp_context context;
    xc_mp_init(&context);
    context.accuracy = XC_MP_ABSOLUTE;
    xc_expression *q = xc_expression_create(&context, source, NULL);
    xc_mp_interval left, right, load;
    xc_mp_interval_init(&context, &left);
    xc_mp_interval_init(&context, &right);
    xc_mp_interval_init(&context, &load);
    bf_t stored, difference;
    bf_init(&context.bf, &stored);
    bf_init(&context.bf, &difference);
    int status = q ? 0 : BF_ST_INVALID_OP;
    double h = ldexp(1.0, -(int)k), load_error = 0;
    size_t at = 0, evaluations = 0;
    for (size_t i = 0; i < n && !status; ++i) {
        row[i] = at;
        if (i) {
            column[at] = i - 1;
            value[at++] = -1;
        }
        column[at] = i;
        value[at++] = 2;
        if (i + 1 < n) {
            column[at] = i + 1;
            value[at++] = -1;
        }
        /* Power-of-two grid endpoints are exactly representable. */
        status |= bf_set_float64(&left.lower, ((double)i + 0.5) * h);
        status |= bf_set(&left.upper, &left.lower);
        status |= bf_set_float64(&right.lower, ((double)i + 1.5) * h);
        status |= bf_set(&right.upper, &right.lower);
        xc_enclosure_work work;
        if (!status)
            status = xc_expression_integrate_enclosed(&context, &load, q, &left, &right, 96, 1024,
                                                      &work);
        if (status)
            break;
        evaluations += work.evaluations;
        status |= bf_mul_2exp(&load.lower, -(slimb_t)k, BF_PREC_INF, BF_RNDN);
        status |= bf_mul_2exp(&load.upper, -(slimb_t)k, BF_PREC_INF, BF_RNDN);
        status |= bf_get_float64(&load.lower, b + i, BF_RNDN) & ~BF_ST_INEXACT;
        status |= bf_set_float64(&stored, b[i]);
        /* Include the binary64 handoff in the load uncertainty. */
        const bf_t *ends[] = {&load.lower, &load.upper};
        for (unsigned end = 0; end < 2; ++end) {
            status |= bf_sub(&difference, ends[end], &stored, BF_PREC_INF, BF_RNDN);
            difference.sign = 0;
            double error;
            status |= bf_get_float64(&difference, &error, BF_RNDU) & ~BF_ST_INEXACT;
            if (error > load_error)
                load_error = error;
        }
    }
    row[n] = at;
    xc_csr_matrix matrix = {n, nnz, row, column, value};
    xc_certified_result solution;
    if (!status)
        status = xc_sparse_solve_certified(&matrix, b, x, XC_IC0, 1e-14, 4 * n, 3, workspace,
                                           work_count, &solution);
    if (!status) {
        /* A^-1 >= 0 and (A^-1*1)_i=i*(n+1-i)/2. Thus its maximum
         * row sum is (n+1)^2/8 on this even grid. Both additions and
         * multiplication round upward; this is a forward-error bound. */
        double inverse_norm = ldexp(1.0, 2 * (int)k - 3);
        double residual = solution.certificate.residual_inf_upper;
        double numerical_error =
            nextafter(inverse_norm * nextafter(residual + load_error, INFINITY), INFINITY);
        printf("{\"unknowns\":%lu,\"center_temperature\":%.17g,\"load_error_upper\":%.17g,"
               "\"residual_upper\":%.17g,\"discrete_forward_error_upper\":%.17g,"
               "\"iterations\":%lu,\"integrand_evaluations\":%lu}\n",
               (unsigned long)n, x[n / 2], load_error, residual, numerical_error,
               (unsigned long)solution.iterations, (unsigned long)evaluations);
    }
    bf_delete(&stored);
    bf_delete(&difference);
    xc_mp_interval_clear(&left);
    xc_mp_interval_clear(&right);
    xc_mp_interval_clear(&load);
    xc_expression_destroy(q);
    xc_mp_end(&context);
    free(row);
    free(column);
    free(value);
    free(b);
    free(x);
    free(workspace);
    if (status)
        fprintf(stderr, "HEAT_PIPELINE status=%d\n", status);
    return status ? 1 : 0;
}

#ifdef XC_HEAT_CORE
int main(void) {
    char *arguments[] = {"heat-pipeline", "3", "exp(-x*x)"};
    int status = run(3, arguments);
    fflush(stdout);
    return status;
}
#else
int main(int argc, char **argv) { return run(argc, argv); }
#endif
