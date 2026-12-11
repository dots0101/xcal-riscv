/* SPDX-License-Identifier: MIT */
/* File consumer for published BLAS accuracy inputs; no generated arithmetic. */
#include "xc_vector.h"
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

int main(int argc, char **argv) {
    if (argc != 3) return 2;
    FILE *input = fopen(argv[1], "rb");
    FILE *output = fopen(argv[2], "wb");
    if (!input || !output) return 2;
    char magic[8];
    uint32_t count;
    if (fread(magic,1,8,input) != 8 || memcmp(magic,"XGEMM1\0\0",8) ||
        fread(&count,4,1,input) != 1 || count != 168) return 2;
    if (fwrite("XGRES1\0\0",1,8,output) != 8 || fwrite(&count,4,1,output) != 1) return 2;
    double *a = malloc(64*64*sizeof(double));
    double *b = malloc(64*64*sizeof(double));
    double *c = malloc(64*64*sizeof(double));
    if (!a || !b || !c) return 2;
    for (uint32_t case_id = 0; case_id < count; ++case_id) {
        uint32_t meta[4];
        if (fread(meta,4,4,input) != 4) return 2;
        const size_t n = meta[1], size = n*n;
        if (n != 32 && n != 64) return 2;
        if (fread(a,8,size,input) != size || fread(b,8,size,input) != size) return 2;
        uint32_t status;
#if defined(XCAL_ACCURACY_PLAIN)
        for (size_t i = 0; i < n; ++i)
            for (size_t j = 0; j < n; ++j) {
                double sum = 0;
                for (size_t k = 0; k < n; ++k) sum = fma(a[i*n+k],b[k*n+j],sum);
                c[i*n+j] = sum;
            }
        status = XC_OK;
#else
        status = (uint32_t)xc_gemm(n,n,n,a,n,b,n,c,n);
#endif
        if (status != XC_OK) return 4;
        if (fwrite(meta,4,4,output) != 4 || fwrite(&status,4,1,output) != 1 ||
            fwrite(c,8,size,output) != size) return 2;
    }
    if (fgetc(input) != EOF) return 2;
    free(a); free(b); free(c);
    if (fclose(input) || fclose(output)) return 2;
    return 0;
}
