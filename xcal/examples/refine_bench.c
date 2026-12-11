/* SPDX-License-Identifier: MIT */
#include "xc_vector.h"
#ifdef XCAL_TARGET
#include "target_io.h"
#else
#include <stdio.h>
#endif
#ifndef BENCH_CASE
#define BENCH_CASE 0
#endif
static double output[20];
#ifndef BENCH_HEAT_N
#define BENCH_HEAT_N 31
#endif
static uint32_t status[4];
static double a[256], b[256], c[256];
static xc_vector_interval intervals[64];
static double workspace_data[(2 * 64 + 15) * 9];
static enum xc_status mass(double x, double *out, size_t m, void *ctx) {
    (void)m;
    double rho = xc_exp(*(double *)ctx * x),
           p[3] = {2 * x * x - 3 * x + 1, 4 * x * (1 - x), 2 * x * x - x};
    for (unsigned i = 0; i < 3; ++i)
        for (unsigned j = 0; j < 3; ++j)
            out[3 * i + j] = rho * p[i] * p[j];
    return XC_OK;
}
static enum xc_status moments(double x, double *out, size_t m, void *ctx) {
    (void)m;
    double rate = *(double *)ctx;
    out[0] = xc_exp(-rate * x);
    out[1] = x * out[0];
    out[2] = x * out[1];
    return XC_OK;
}
static enum xc_status field(const xc_dual *x, size_t n, xc_dual *y, size_t m, void *ctx) {
    (void)n;
    (void)m;
    (void)ctx;
    y[0] = xd_add(xd_mul(x[0], x[1]), xd_sin(x[2]));
    y[1] = xd_add(xd_mul(x[0], x[0]), x[2]);
    y[2] = xd_mul(x[1], x[2]);
    return XC_OK;
}
static double endpoint(double x, double da, double db, void *ctx) {
    (void)x;
    (void)ctx;
    return 1 / xc_sqrt(da) / xc_sqrt(db);
}
/* Stable divided difference for exp(x)/(x-c). Explicit regularization avoids
 * subtracting nearly equal exp values near the Cauchy pole. */
static double pv_regular(double x, void *ctx) {
    double c = *(double *)ctx, t = x - c;
    return xc_exp(c) * (t == 0 ? 1 : xc_expm1(t) / t);
}
static enum xc_status pv_vector(double x, double *y, size_t m, void *ctx) {
    (void)m;
    y[0] = pv_regular(x, ctx);
    return XC_OK;
}
int main(void) {
    /* Runtime generation is included in the end-to-end cost. */
    uint32_t seed = 0x13579bd;
    for (unsigned i = 0; i < 256; ++i) {
        seed = 1664525u * seed + 1013904223u;
        a[i] = ((int32_t)(seed >> 8) - 0x800000) * 0x1p-18;
        seed = 1664525u * seed + 1013904223u;
        b[i] = ((int32_t)(seed >> 8) - 0x800000) * 0x1p-19;
    }
    xc_vector_workspace w = {intervals, workspace_data, 64,
                             sizeof(workspace_data) / sizeof(*workspace_data)};
    xc_vector_result r = {0};
    xc_integral_result sr = {0};
    double param = .7, at[9];
    for (unsigned i = 0; i < 9; ++i)
        at[i] = 1e-10;
    if (BENCH_CASE == 0) {
        unsigned flags;
        output[0] = xc_dot64(a, 1, b, 1, 256, &flags);
        status[0] = flags;
        /* A real failure mode: catastrophic product cancellation. */
        a[0] = 1e300;
        a[1] = 1;
        a[2] = -1e300;
        b[0] = b[1] = b[2] = 1;
        output[1] = xc_dot64(a, 1, b, 1, 3, &flags);
        status[1] = flags;
    } else if (BENCH_CASE == 1) {
        status[0] = xc_gemm(8, 8, 16, a, 16, b, 8, c, 8);
        for (unsigned i = 0; i < 20; ++i)
            output[i] = c[i];
    } else if (BENCH_CASE == 2) {
        status[0] = xc_integrate_vector(mass, &param, 9, 0, 1, at, 1e-10, 10000, &w, output,
                                        output + 9, &r);
    } else if (BENCH_CASE == 3) {
        double x[3] = {.7, -1.2, .3};
        xc_dual work[6];
        status[0] = xc_jacobian(field, 0, x, 3, 3, output, output + 3, work, 6);
        output[12] = xc_divergence(output + 3, 3);
        xc_curl3(output + 3, output + 13);
    } else if (BENCH_CASE == 4) {
        status[0] = xc_integrate_tanh_sinh(endpoint, 0, 0, 1, 1e-10, 1e-10, 10, 50000, &sr);
        output[0] = sr.value;
        output[1] = sr.error;
        r.evaluations = sr.evaluations;
    } else if (BENCH_CASE == 5) {
        double residue = xc_exp(param);
        status[0] = xc_integrate_vector_pv(pv_vector, &param, 1, 0, 2, &param, &residue, 1, at,
                                           1e-10, 10000, &w, output, output + 1, &r);
    } else if (BENCH_CASE == 6) {
        double tmp[9];
        param = 1.3;
        status[0] = xc_integrate_vector_improper(moments, &param, 3, 0, 0, 0, 1, at, 1e-10, 10000,
                                                 &w, output, output + 3, &r, tmp, 9);
    } else if (BENCH_CASE == 7) {
        /* -d/dx(exp(rate*x) du/dx)=source, u(0)=u(1)=0. Conservative
         * centered discretization. Manufactured u=sin(pi*x) verifies the
         * complete assembly/solve pipeline, including discretization error. */
        enum { N = BENCH_HEAT_N };
        size_t row[N + 1], column[3 * N];
        double entries[3 * N], rhs[N], solution[N] = {0}, work[6 * N];
        double h = 1.0 / (N + 1), pi = 3.14159265358979323846;
        size_t used = 0;
        for (unsigned i = 0; i < N; ++i) {
            double x = (i + 1) * h, km = xc_exp(param * (x - h * .5)) / (h * h),
                   kp = xc_exp(param * (x + h * .5)) / (h * h);
            row[i] = used;
            if (i) {
                column[used] = i - 1;
                entries[used++] = -km;
            }
            column[used] = i;
            entries[used++] = km + kp;
            if (i + 1 < N) {
                column[used] = i + 1;
                entries[used++] = -kp;
            }
            rhs[i] = xc_exp(param * x) * (pi * pi * xc_sin(pi * x) - param * pi * xc_cos(pi * x));
        }
        row[N] = used;
        xc_csr_matrix matrix = {N, used, row, column, entries};
        xc_solver_result solved;
        status[0] = xc_pcg(&matrix, rhs, solution, 1e-9, 1e-10, 4 * N, work, 6 * N, &solved);
        for (unsigned i = 0; i < N; ++i) {
            double err = xc_fabs(solution[i] - xc_sin(pi * (i + 1) * h));
            if (err > output[0])
                output[0] = err;
        }
        output[1] = solved.residual;
        output[2] = (double)solved.iterations;
        for (unsigned i = 0; i < 17; ++i)
            output[3 + i] = solution[i];
    }
    status[2] = (uint32_t)r.evaluations;
    status[3] = BENCH_CASE;
#ifdef XCAL_TARGET
    if (target_write(output, sizeof output) != (long)sizeof output)
        return 2;
    if (target_write(status, sizeof status) != (long)sizeof status)
        return 2;
#else
    fwrite(output, 1, sizeof output, stdout);
    fwrite(status, 1, sizeof status, stdout);
#endif
    return status[0] & ~(BENCH_CASE == 0 ? 1u : 0u) ? 1 : 0;
}
