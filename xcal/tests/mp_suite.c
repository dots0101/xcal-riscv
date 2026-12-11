/* SPDX-License-Identifier: MIT -- real target multiprecision API exercise. */
#include "xc_mp.h"
#include <stddef.h>
#ifndef XC_MP_BITS
#define XC_MP_BITS 128
#endif
#ifdef __riscv
#include "target_io.h"
static void emit(const char*s){size_t n=0;while(s[n])n++;target_write(s,n);}
#else
#include <stdio.h>
static void emit(const char*s){fputs(s,stdout);}
#endif
static void result(xc_mp_context*c,const char*name,const bf_t*r,int status){size_t n;char*s=bf_ftoa(&n,r,10,XC_MP_BITS*301/1000-4,BF_RNDN|BF_FTOA_FORMAT_FIXED);emit("{\"name\":\"");emit(name);emit("\",\"result\":\"");emit(s?s:"NaN");emit("\",\"ok\":");emit((status&(BF_ST_INVALID_OP|BF_ST_MEM_ERROR|XC_MP_NO_CONVERGENCE))?"false":"true");emit("}\n");if(s)bf_free(&c->bf,s);}
static int expneg(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)o;bf_t t;bf_init(&c->bf,&t);bf_set(&t,x);bf_neg(&t);int s=bf_exp(r,&t,p,BF_RNDN);bf_delete(&t);return s;}
static int gaussian(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)o;bf_t t;bf_init(&c->bf,&t);int s=bf_mul(&t,x,x,p+32,BF_RNDN);bf_neg(&t);s|=bf_exp(r,&t,p,BF_RNDN);bf_delete(&t);return s;}
static int cauchy(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)o;bf_t t,d;bf_init(&c->bf,&t);bf_init(&c->bf,&d);int s=bf_mul(&t,x,x,p+32,BF_RNDN);s|=bf_add_si(&t,&t,1,p+32,BF_RNDN);bf_set_ui(&d,1);s|=bf_div(r,&d,&t,p,BF_RNDN);bf_delete(&t);bf_delete(&d);return s;}
static int one(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)c;(void)x;(void)p;(void)o;return bf_set_ui(r,1);}
static int exponential(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)c;(void)o;return bf_exp(r,x,p,BF_RNDN);}
static int exprel(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)o;if(bf_is_zero(x))return bf_set_ui(r,1);bf_t t;bf_init(&c->bf,&t);int s=xc_mp_eval(c,XCMP_EXPM1,&t,x,0,p+32);s|=bf_div(r,&t,x,p,BF_RNDN);bf_delete(&t);return s;}
static int cubic(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)c;(void)o;int s=bf_mul(r,x,x,p+32,BF_RNDN);s|=bf_mul(r,r,x,p+32,BF_RNDN);s|=bf_add_si(r,r,-2,p,BF_RNDN);return s;}
static int cubic_derivative(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)c;(void)o;int s=bf_mul(r,x,x,p+32,BF_RNDN);s|=bf_mul_ui(r,r,3,p,BF_RNDN);return s;}
static int cos_minus_x(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)c;(void)o;int s=bf_cos(r,x,p+32,BF_RNDN);s|=bf_sub(r,r,x,p,BF_RNDN);return s;}
static int cos_minus_x_derivative(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)c;(void)o;int s=bf_sin(r,x,p+32,BF_RNDN);bf_neg(r);s|=bf_add_si(r,r,-1,p,BF_RNDN);return s;}
static int gaussian_minus_half(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)o;bf_t a,h;bf_init(&c->bf,&a);bf_init(&c->bf,&h);bf_set_zero(&a,0);bf_set_ui(&h,1);bf_mul_2exp(&h,-1,p,BF_RNDN);int s=xc_mp_integrate(c,r,gaussian,0,&a,x,p+32);s|=bf_sub(r,r,&h,p,BF_RNDN);bf_delete(&a);bf_delete(&h);return s;}
static int logarithm(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)c;(void)o;return bf_log(r,x,p,BF_RNDN);}
static int inverse_sqrt(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)o;bf_t t,one;bf_init(&c->bf,&t);bf_init(&c->bf,&one);bf_set_ui(&one,1);int s=bf_sqrt(&t,x,p+32,BF_RNDN);s|=bf_div(r,&one,&t,p,BF_RNDN);bf_delete(&t);bf_delete(&one);return s;}
static int inverse_sqrt_right(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){bf_t t;bf_init(&c->bf,&t);bf_set_ui(&t,1);int s=bf_sub(&t,&t,x,p+32,BF_RNDN);s|=inverse_sqrt(c,r,&t,p,o);bf_delete(&t);return s;}
static int odd_tail(xc_mp_context*c,bf_t*r,const bf_t*x,limb_t p,void*o){(void)o;bf_t t;bf_init(&c->bf,&t);int s=bf_mul(&t,x,x,p+32,BF_RNDN);s|=bf_add_si(&t,&t,1,p+32,BF_RNDN);s|=bf_div(r,x,&t,p,BF_RNDN);bf_delete(&t);return s;}
int main(void){
 const char*names[]={"add","sub","mul","div","pow","sqrt","exp","exp2","expm1","log","log2","log10","log1p","sin","cos","tan","asin","acos","atan","atan2","sinh","cosh","tanh","asinh","acosh","atanh","sec","csc","cot","asec","acsc","acot","sech","csch","coth","asech","acsch","acoth"};
 xc_mp_context c;xc_mp_init(&c);bf_t a,b,r,z;bf_init(&c.bf,&a);bf_init(&c.bf,&b);bf_init(&c.bf,&r);bf_init(&c.bf,&z);int fail=0;
#ifndef XC_MP_REGRESSIONS_ONLY
 for(unsigned i=0;i<sizeof(names)/sizeof(names[0]);i++){
  const char*input=(i==XCMP_ACOSH||i==XCMP_ASEC||i==XCMP_ACSC||i==XCMP_ACOTH)?"1.375":"0.375";
  bf_atof(&a,input,0,10,XC_MP_BITS+64,BF_RNDN);bf_atof(&b,"1.25",0,10,XC_MP_BITS+64,BF_RNDN);
  int s=xc_mp_eval(&c,(xc_mp_op)i,&r,&a,&b,XC_MP_BITS);result(&c,names[i],&r,s);fail|=s&(BF_ST_INVALID_OP|BF_ST_MEM_ERROR|XC_MP_NO_CONVERGENCE);
 }
 bf_atof(&a,"-1000",0,10,XC_MP_BITS+64,BF_RNDN);int s=xc_mp_eval(&c,XCMP_SINH,&r,&a,0,XC_MP_BITS);result(&c,"sinh_negative_large",&r,s);
 bf_atof(&a,"1e-100",0,10,XC_MP_BITS+64,BF_RNDN);s=xc_mp_eval(&c,XCMP_EXPM1,&r,&a,0,XC_MP_BITS);result(&c,"expm1_tiny",&r,s);s=xc_mp_eval(&c,XCMP_LOG1P,&r,&a,0,XC_MP_BITS);result(&c,"log1p_tiny",&r,s);
 bf_atof(&a,"1e100",0,10,XC_MP_BITS+64,BF_RNDN);s=xc_mp_eval(&c,XCMP_SIN,&r,&a,0,XC_MP_BITS);result(&c,"sin_huge",&r,s);
 bf_atof(&a,"-8",0,10,XC_MP_BITS+64,BF_RNDN);s=xc_mp_rootn(&c,&r,&a,3,XC_MP_BITS);result(&c,"odd_root",&r,s);
 bf_set_zero(&z,0);s=xc_mp_integrate_infinite(&c,&r,expneg,0,&z,1,XC_MP_BITS);result(&c,"exp_tail",&r,s);
 s=xc_mp_integrate_infinite(&c,&r,gaussian,0,&z,0,XC_MP_BITS);result(&c,"gaussian_whole",&r,s);
 s=xc_mp_integrate_infinite(&c,&r,cauchy,0,&z,0,XC_MP_BITS);result(&c,"cauchy_whole",&r,s);
 bf_set_si(&a,-1);bf_set_ui(&b,2);s=xc_mp_integrate_pv(&c,&r,one,0,0,&a,&b,&z,XC_MP_BITS);result(&c,"pv_inverse_x",&r,s);
 bf_set_ui(&b,1);s=xc_mp_integrate_pv(&c,&r,exponential,exprel,0,&a,&b,&z,XC_MP_BITS);result(&c,"pv_exp_x",&r,s);
 unsigned iterations=0;bf_set_ui(&a,1);bf_set_ui(&b,2);
 s=xc_mp_root(&c,&r,cubic,cubic_derivative,0,&a,&b,XC_MP_BITS,&iterations);result(&c,"root_cubic",&r,s);
 s=xc_mp_root(&c,&r,cubic,0,0,&a,&b,XC_MP_BITS,&iterations);result(&c,"root_cubic_bisection",&r,s);
 bf_set_zero(&a,0);bf_set_ui(&b,1);
 s=xc_mp_root(&c,&r,cos_minus_x,cos_minus_x_derivative,0,&a,&b,XC_MP_BITS,&iterations);result(&c,"root_cos_minus_x",&r,s);
 s=xc_mp_root(&c,&r,gaussian_minus_half,gaussian,0,&a,&b,XC_MP_BITS,&iterations);result(&c,"root_gaussian_integral",&r,s);
#else
 int s=0;
#endif
 bf_set_zero(&a,0);bf_set_zero(&z,0);bf_set_ui(&b,1);
 s=xc_mp_integrate(&c,&r,logarithm,0,&a,&b,XC_MP_BITS);result(&c,"endpoint_log",&r,s);
 s=xc_mp_integrate(&c,&r,inverse_sqrt,0,&a,&b,XC_MP_BITS);result(&c,"endpoint_inverse_sqrt",&r,s);
 s=xc_mp_integrate(&c,&r,inverse_sqrt_right,0,&a,&b,XC_MP_BITS);result(&c,"endpoint_inverse_sqrt_right",&r,s);
#ifndef XC_MP_REGRESSIONS_ONLY
 s=xc_mp_integrate_infinite(&c,&r,odd_tail,0,&z,0,XC_MP_BITS);bf_set_ui(&r,(s&(XC_MP_NO_CONVERGENCE|BF_ST_INVALID_OP))!=0);result(&c,"divergent_odd_whole_rejected",&r,0);
#endif
 s=xc_mp_integrate_infinity_pv(&c,&r,odd_tail,0,XC_MP_BITS);result(&c,"infinity_pv_odd",&r,s);
 bf_set_si(&a,-1);bf_set_ui(&b,2);bf_t coefficient;bf_init(&c.bf,&coefficient);bf_set_ui(&coefficient,1);
 xc_mp_laurent_term terms[]={{&z,&coefficient,3},{&z,&coefficient,1}};
 s=xc_mp_integrate_laurent_pv(&c,&r,0,0,&a,&b,terms,2,XC_MP_BITS);result(&c,"laurent_pv_odd",&r,s);
 terms[0].order=2;s=xc_mp_integrate_laurent_pv(&c,&r,0,0,&a,&b,terms,2,XC_MP_BITS);bf_set_ui(&r,(s&BF_ST_INVALID_OP)!=0);result(&c,"laurent_pv_even_rejected",&r,0);bf_delete(&coefficient);
 bf_atof(&a,"1e-100",0,10,XC_MP_BITS+64,BF_RNDN);s=xc_mp_li(&c,&r,&a,XC_MP_BITS);result(&c,"li_tiny",&r,s);
 bf_delete(&a);bf_delete(&b);bf_delete(&r);bf_delete(&z);xc_mp_end(&c);return fail?1:0;
}
