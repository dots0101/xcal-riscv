/* SPDX-License-Identifier: MIT */
#include "xc_verify.h"
#include "xc_acc.h"
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
#include "xc_acc_mmio.h"
#ifndef XCAL_MMIO_BASE
#define XCAL_MMIO_BASE UINT32_C(0x60000000)
#endif
#endif

/* No callback occurs while a hardware context is live. Hardware users must
 * serialize the device just as for xc_dot64; software state is on the stack.
 */
typedef struct { xc_acc value; } accumulator;
static void clear(accumulator *a) {
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
    (void)a; xc_mmio_clear((xc_acc_mmio){(volatile uint32_t *)(uintptr_t)XCAL_MMIO_BASE});
#elif defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)a; xc_acc_hw_clear();
#else
    xc_acc_clear(&a->value);
#endif
}
static void product(accumulator *a,double x,double y) {
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
    (void)a; xc_mmio_product((xc_acc_mmio){(volatile uint32_t *)(uintptr_t)XCAL_MMIO_BASE},xc_double_bits(x),xc_double_bits(y));
#elif defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)a; xc_acc_hw_product(xc_double_bits(x),xc_double_bits(y));
#else
    xc_acc_product_bits(&a->value,xc_double_bits(x),xc_double_bits(y));
#endif
}
static double round_to(accumulator *a,enum xc_round mode) {
#if defined(XCAL_DOT_MMIO) && XCAL_DOT_MMIO
    (void)a; return xc_bits_double(xc_mmio_round((xc_acc_mmio){(volatile uint32_t *)(uintptr_t)XCAL_MMIO_BASE},mode,0));
#elif defined(__riscv) && defined(XCAL_DOT_NATIVE) && XCAL_DOT_NATIVE
    (void)a; uint32_t lo,hi;
    /* The mode is an instruction immediate, so keep explicit encodings. */
    if(mode==XC_RDN) {
        __asm__ volatile(".insn r 0x2b,3,2,%0,x0,x0\n\t.insn r 0x2b,4,2,%1,x0,x0":"=&r"(lo),"=r"(hi)::"memory");
    } else if(mode==XC_RUP) {
        __asm__ volatile(".insn r 0x2b,3,3,%0,x0,x0\n\t.insn r 0x2b,4,3,%1,x0,x0":"=&r"(lo),"=r"(hi)::"memory");
    } else return xc_bits_double(xc_acc_hw_round());
    return xc_bits_double((uint64_t)hi<<32|lo);
#else
    return xc_bits_double(xc_acc_round_bits(&a->value,mode));
#endif
}
static int finite(double x) { return (xc_double_bits(x)&UINT64_C(0x7ff0000000000000))!=UINT64_C(0x7ff0000000000000); }
static double absolute(double x) { return xc_bits_double(xc_double_bits(x)&UINT64_C(0x7fffffffffffffff)); }
static double up(double x) {
    uint64_t bits=xc_double_bits(x);
    return bits>=UINT64_C(0x7ff0000000000000)?x:xc_bits_double(bits+1);
}
static int valid(const xc_csr_matrix *a,const double *b,const double *x) {
    if(!a||!a->n||!a->row||!a->column||!a->value||!b||!x||a->row[0]||a->row[a->n]!=a->nnz)return 0;
    for(size_t i=0;i<a->n;++i) {
        if(!finite(b[i])||!finite(x[i])||a->row[i]>a->row[i+1]||a->row[i+1]>a->nnz||a->row[i+1]-a->row[i]>=UINT32_MAX)return 0;
        for(size_t k=a->row[i];k<a->row[i+1];++k)if(a->column[k]>=a->n||!finite(a->value[k]))return 0;
    }
    return 1;
}
static void row_residual(accumulator *s,const xc_csr_matrix *a,const double *b,const double *x,size_t i) {
    clear(s); product(s,b[i],1);
    for(size_t k=a->row[i];k<a->row[i+1];++k) product(s,-a->value[k],x[a->column[k]]);
}
enum xc_status xc_residual_exact(const xc_csr_matrix *a,const double *b,const double *x,double *r) {
    if(!r||!valid(a,b,x))return XC_BAD_ARGUMENT;
    for(size_t i=0;i<a->n;++i) {
        accumulator s; row_residual(&s,a,b,x,i); r[i]=round_to(&s,XC_RNE);
    }
    return XC_OK;
}
enum xc_status xc_verify_solution(const xc_csr_matrix *a,const double *b,const double *x,xc_solution_certificate *out) {
    if(!out)return XC_BAD_ARGUMENT;
    *out=(xc_solution_certificate){0,0,0};
    if(!valid(a,b,x))return XC_BAD_ARGUMENT;
    for(size_t i=0;i<a->n;++i) {
        accumulator s; row_residual(&s,a,b,x,i);
        double lo=absolute(round_to(&s,XC_RDN)),hi=absolute(round_to(&s,XC_RUP));
        double numerator=lo>hi?lo:hi;
        clear(&s); product(&s,absolute(b[i]),1);
        for(size_t k=a->row[i];k<a->row[i+1];++k)product(&s,absolute(a->value[k]),absolute(x[a->column[k]]));
        double denominator=round_to(&s,XC_RDN);
        double bound=numerator==0?0:denominator==0?xc_bits_double(UINT64_C(0x7ff0000000000000)):up(numerator/denominator);
        if(numerator>out->residual_inf_upper)out->residual_inf_upper=numerator;
        if(bound>out->componentwise_backward_error_upper) {
            out->componentwise_backward_error_upper=bound; out->worst_row=i;
        }
    }
    return XC_OK;
}
