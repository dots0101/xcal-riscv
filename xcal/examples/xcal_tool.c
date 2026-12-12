/* SPDX-License-Identifier: MIT
 * A file-based interface to the same C library used on RV32.
 */
#include "xc_verify.h"
#include "xc_acc.h"
#include "calculus_command.h"
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    xc_csr_matrix matrix;
    size_t *row, *column;
    double *value, *rhs, *solution;
} problem;
static int fits(uint64_t count, size_t element_size) { return count <= SIZE_MAX / element_size; }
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
static void release(problem *p) {
    free(p->row);
    free(p->column);
    free(p->value);
    free(p->rhs);
    free(p->solution);
    memset(p, 0, sizeof(*p));
}
static int load_problem(const char *path, problem *p) {
    FILE *f = fopen(path, "rb");
    if (!f) {
        perror(path);
        return 0;
    }
    unsigned char magic[8];
    uint32_t n, nnz;
    int ok = 0;
    if (fread(magic, 1, 8, f) != 8 || memcmp(magic, "XCSR64\0\1", 8) || !read32(f, &n) ||
        !read32(f, &nnz) || !n)
        goto done;
    uint64_t expected = 16 + 4 * ((uint64_t)n + 1 + nnz) + 8 * ((uint64_t)nnz + n);
    if (fseek(f, 0, SEEK_END) || ftell(f) < 0 || (uint64_t)ftell(f) != expected ||
        fseek(f, 16, SEEK_SET))
        goto done;
    if (!fits((uint64_t)n + 1, sizeof(size_t)) || !fits(nnz, sizeof(size_t)) ||
        !fits(n, sizeof(double)) || !fits(nnz, sizeof(double)))
        goto done;
    p->row = malloc(((size_t)n + 1) * sizeof(size_t));
    p->column = malloc((nnz ? nnz : 1) * sizeof(size_t));
    p->value = malloc((nnz ? nnz : 1) * sizeof(double));
    p->rhs = malloc(n * sizeof(double));
    p->solution = calloc(n, sizeof(double));
    if (!p->row || !p->column || !p->value || !p->rhs || !p->solution)
        goto done;
    for (size_t i = 0; i <= (size_t)n; ++i) {
        uint32_t v;
        if (!read32(f, &v))
            goto done;
        p->row[i] = v;
    }
    for (size_t i = 0; i < nnz; ++i) {
        uint32_t v;
        if (!read32(f, &v))
            goto done;
        p->column[i] = v;
    }
    for (size_t i = 0; i < nnz; ++i)
        if (!read64(f, &p->value[i]))
            goto done;
    for (size_t i = 0; i < n; ++i)
        if (!read64(f, &p->rhs[i]))
            goto done;
    p->matrix = (xc_csr_matrix){n, nnz, p->row, p->column, p->value};
    ok = 1;
done:
    fclose(f);
    if (!ok) {
        fprintf(stderr, "Invalid XCSR64 problem: %s\n", path);
        release(p);
    }
    return ok;
}
static int load_solution(const char *path, problem *p) {
    FILE *f = fopen(path, "r");
    if (!f) {
        perror(path);
        return 0;
    }
    char line[512];
    int ok = 0;
    size_t rows, cols;
    if (!fgets(line, sizeof(line), f))
        goto done;
    line[strcspn(line, "\r\n")] = 0;
    if (strcmp(line, "%%MatrixMarket matrix array real general"))
        goto done;
    do {
        if (!fgets(line, sizeof(line), f))
            goto done;
    } while (line[0] == '%');
    char extra;
    if (sscanf(line, "%zu %zu %c", &rows, &cols, &extra) != 2 || rows != p->matrix.n || cols != 1)
        goto done;
    for (size_t i = 0; i < rows; ++i)
        if (fscanf(f, "%lf", &p->solution[i]) != 1 || !xc_finite(p->solution[i]))
            goto done;
    if (fscanf(f, " %c", &extra) != EOF)
        goto done;
    ok = 1;
done:
    fclose(f);
    if (!ok)
        fprintf(stderr, "Expected a finite Matrix Market array vector with %zu rows\n",
                p->matrix.n);
    return ok;
}
static int write_solution(const char *path, const problem *p) {
    FILE *f = fopen(path, "w");
    if (!f) {
        perror(path);
        return 0;
    }
    fprintf(f, "%%%%MatrixMarket matrix array real general\n%zu 1\n", p->matrix.n);
    for (size_t i = 0; i < p->matrix.n; ++i)
        fprintf(f, "%.17g\n", p->solution[i]);
    int ok = !ferror(f);
    return fclose(f) == 0 && ok;
}
static int positive_number(const char *s, double *v) {
    char *end;
    errno = 0;
    *v = strtod(s, &end);
    return end != s && !*end && !errno && xc_finite(*v) && *v > 0;
}
static void print_number(double v) {
    if (xc_finite(v))
        printf("%.17g", v);
    else
        printf("null");
}
int main(int argc, char **argv) {
    int calculus = xc_calculus_command(argc, argv);
    if (calculus >= 0)
        return calculus;
    if (argc < 4 || argc > 6 || (!strcmp(argv[1], "verify") && argc > 5) ||
        (strcmp(argv[1], "solve") && strcmp(argv[1], "verify"))) {
        fprintf(
            stderr,
            "Usage:\n  xcal solve problem.xcsr solution.mtx [ic0|jacobi [relative_tolerance]]\n"
            "  xcal verify problem.xcsr solution.mtx [maximum_backward_error]\n"
            "Prepare Matrix Market input with tools/import_matrix.py. Default tolerance: 1e-8.\n");
        xc_calculus_usage();
        return 2;
    }
    int solve = !strcmp(argv[1], "solve"), code = 2;
    double tolerance = 1e-8;
    enum xc_preconditioner mode = XC_IC0;
    if (solve && argc >= 5) {
        if (!strcmp(argv[4], "jacobi"))
            mode = XC_JACOBI;
        else if (strcmp(argv[4], "ic0"))
            return 2;
    }
    if ((solve && argc == 6 && !positive_number(argv[5], &tolerance)) ||
        (!solve && argc == 5 && !positive_number(argv[4], &tolerance)))
        return 2;
    problem p = {0};
    if (!load_problem(argv[2], &p))
        return 2;
    xc_solver_result result = {0};
    xc_solution_certificate cert;
    size_t refinements = 0;
    if (solve) {
        size_t n = p.matrix.n, factor_count = mode == XC_IC0 ? p.matrix.nnz : 0;
        if (n > (SIZE_MAX - factor_count) / 8 || (8 * n + factor_count) > SIZE_MAX / sizeof(double))
            goto done;
        size_t count = 8 * n + factor_count;
        double *work = malloc(count * sizeof(double));
        if (!work)
            goto done;
        xc_certified_result solved;
        enum xc_status status = xc_sparse_solve_certified(
            &p.matrix, p.rhs, p.solution, mode, tolerance, 20000, 8, work, count, &solved);
        result.iterations = solved.iterations;
        result.status = solved.status;
        refinements = solved.refinement_steps;
        cert = solved.certificate;
        free(work);
        if (status != XC_OK) {
            fprintf(stderr, "Solver stopped with status=%d after %zu iterations\n", status,
                    result.iterations);
            code = 4;
            goto done;
        }
    } else {
        if (!load_solution(argv[3], &p))
            goto done;
        if (xc_verify_solution(&p.matrix, p.rhs, p.solution, &cert) != XC_OK) {
            fprintf(stderr, "Invalid matrix/vector data\n");
            goto done;
        }
    }
    int accepted = cert.componentwise_backward_error_upper <= tolerance;
    if (solve && !write_solution(argv[3], &p))
        goto done;
    printf("{\"n\":%zu,\"nnz\":%zu,\"iterations\":%zu,\"refinement_steps\":%zu,\"residual_inf_"
           "upper\":",
           p.matrix.n, p.matrix.nnz, result.iterations, refinements);
    print_number(cert.residual_inf_upper);
    printf(",\"backward_error_upper\":");
    print_number(cert.componentwise_backward_error_upper);
    printf(",\"worst_row\":%zu,\"threshold\":%.17g,\"certificate_passed\":%s}\n", cert.worst_row,
           tolerance, accepted ? "true" : "false");
    code = accepted ? 0 : 4;
done:
    release(&p);
    return code;
}
