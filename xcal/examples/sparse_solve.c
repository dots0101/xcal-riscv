/* SPDX-License-Identifier: MIT
 * Standalone host tool: no Python, NumPy, SciPy or system libm at solve time.
 * prepare_sparse.py converts Matrix Market inputs once, using Python stdlib.
 */
#include "xc_sparse.h"
#include "xc_acc.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <errno.h>

static int read32(FILE *f, uint32_t *v) {
    unsigned char b[4];
    if (fread(b, 1, 4, f) != 4)
        return 0;
    *v = (uint32_t)b[0] | (uint32_t)b[1] << 8 | (uint32_t)b[2] << 16 | (uint32_t)b[3] << 24;
    return 1;
}
static int read64(FILE *f, double *v) {
    uint32_t lo, hi;
    if (!read32(f, &lo) || !read32(f, &hi))
        return 0;
    *v = xc_bits_double((uint64_t)hi << 32 | lo);
    return 1;
}
static int fits(size_t count, size_t item_size) { return count <= SIZE_MAX / item_size; }
int main(int argc, char **argv) {
    if (argc < 4 || argc > 6) {
        fprintf(stderr,
                "Usage: sparse_solve input.xcsr solution.mtx jacobi|ic0 [rtol [maxiter]]\n");
        return 2;
    }
    enum xc_preconditioner mode;
    if (!strcmp(argv[3], "jacobi"))
        mode = XC_JACOBI;
    else if (!strcmp(argv[3], "ic0"))
        mode = XC_IC0;
    else {
        fprintf(stderr, "Unknown preconditioner\n");
        return 2;
    }
    double rtol = 1e-8;
    size_t limit = 20000;
    char *end;
    if (argc >= 5) {
        errno = 0;
        rtol = strtod(argv[4], &end);
        if (errno || *end || !(rtol > 0) || !xc_finite(rtol))
            return 2;
    }
    if (argc >= 6) {
        errno = 0;
        unsigned long long v = strtoull(argv[5], &end, 10);
        if (errno || *end || !v || v > SIZE_MAX || argv[5][0] == '-')
            return 2;
        limit = (size_t)v;
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) {
        perror(argv[1]);
        return 2;
    }
    unsigned char magic[8];
    uint32_t n, nnz;
    if (fread(magic, 1, 8, f) != 8 || memcmp(magic, "XCSR64\0\1", 8) || !read32(f, &n) ||
        !read32(f, &nnz) || !n) {
        fclose(f);
        return 2;
    }
    long data_start = ftell(f);
    if (fseek(f, 0, SEEK_END) || ftell(f) < 0) {
        fclose(f);
        return 2;
    }
    uint64_t expected = 16 + 4 * ((uint64_t)n + 1 + nnz) + 8 * ((uint64_t)nnz + n);
    if ((uint64_t)ftell(f) != expected || fseek(f, data_start, SEEK_SET) ||
        n > (SIZE_MAX - nnz) / 6 || !fits((size_t)n + 1, sizeof(size_t)) ||
        !fits(nnz, sizeof(size_t)) || !fits(6 * (size_t)n + nnz, sizeof(double))) {
        fclose(f);
        return 2;
    }
    size_t *row = calloc((size_t)n + 1, sizeof(*row)), *col = calloc(nnz ? nnz : 1, sizeof(*col));
    double *val = calloc(nnz ? nnz : 1, sizeof(*val)), *b = calloc(n, sizeof(*b)),
           *x = calloc(n, sizeof(*x));
    size_t count = 6 * (size_t)n + nnz;
    double *work = calloc(count, sizeof(*work));
    int code = 2;
    if (!row || !col || !val || !b || !x || !work)
        goto cleanup;
    for (size_t i = 0; i <= (size_t)n; ++i) {
        uint32_t v;
        if (!read32(f, &v))
            goto cleanup;
        row[i] = v;
    }
    for (size_t i = 0; i < nnz; ++i) {
        uint32_t v;
        if (!read32(f, &v))
            goto cleanup;
        col[i] = v;
    }
    for (size_t i = 0; i < nnz; ++i)
        if (!read64(f, &val[i]))
            goto cleanup;
    for (size_t i = 0; i < n; ++i)
        if (!read64(f, &b[i]))
            goto cleanup;
    xc_csr_matrix a = {n, nnz, row, col, val};
    xc_solver_result result;
    clock_t start = clock();
    enum xc_status status = xc_sparse_pcg(&a, b, x, mode, 0, rtol, limit, work, count, &result);
    double seconds = (double)(clock() - start) / CLOCKS_PER_SEC;
    FILE *output = fopen(argv[2], "w");
    if (!output) {
        perror(argv[2]);
        goto cleanup;
    }
    fprintf(output,
            "%%%%MatrixMarket matrix array real general\n%% Xcal status=%d iterations=%zu\n%u 1\n",
            status, result.iterations, n);
    for (size_t i = 0; i < n; ++i)
        fprintf(output, "%.17g\n", x[i]);
    if (ferror(output)) {
        fclose(output);
        goto cleanup;
    }
    if (fclose(output))
        goto cleanup;
    printf("{\"n\":%u,\"nnz\":%u,\"status\":%d,\"iterations\":%zu,\"reported_residual\":%.17g,"
           "\"solve_cpu_seconds\":%.9g,\"workspace_bytes\":%zu}\n",
           n, nnz, status, result.iterations, result.residual, seconds, count * sizeof(double));
    code = status == XC_OK ? 0 : 4;
cleanup:
    free(row);
    free(col);
    free(val);
    free(b);
    free(x);
    free(work);
    fclose(f);
    return code;
}
