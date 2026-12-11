/* SPDX-License-Identifier: MIT -- minimal freestanding support for libbf.
 * Allocations use 16-byte alignment, segregated free lists, and local coalescing. */
#include <stddef.h>
#include <stdint.h>
#include <stdarg.h>
#include "target_io.h"
#define WEAK __attribute__((weak))
#ifndef XC_MP_HEAP_BYTES
#define XC_MP_HEAP_BYTES (2u*1024u*1024u)
#endif
_Alignas(16) static unsigned char arena[XC_MP_HEAP_BYTES];
typedef struct Block {
 size_t size_flags,prev_size;
 struct Block *next_free,*prev_free;
} Block;
static Block *bins[32];
static unsigned heap_initialized;
static size_t block_size(const Block *b){return b->size_flags&~(size_t)15;}
static unsigned size_class(size_t n){return 31u-(unsigned)__builtin_clz((unsigned)n);}
static Block *physical_next(Block *b){
 unsigned char *p=(unsigned char*)(b+1)+block_size(b);
 return p<arena+sizeof(arena)?(Block*)p:0;
}
static void unlink_free(Block *b){
 if(b->prev_free)b->prev_free->next_free=b->next_free;
 else bins[size_class(block_size(b))]=b->next_free;
 if(b->next_free)b->next_free->prev_free=b->prev_free;
}
static void link_free(Block *b){
 unsigned k=size_class(block_size(b));b->prev_free=0;b->next_free=bins[k];
 if(b->next_free)b->next_free->prev_free=b;bins[k]=b;
}
static void use_block(Block *b,size_t n){
 size_t old=block_size(b);
 if(old>=n+sizeof(Block)+16){
  b->size_flags=n|1;Block *tail=(Block*)((unsigned char*)(b+1)+n);
  tail->size_flags=old-n-sizeof(Block);tail->prev_size=n;
  Block *next=physical_next(tail);if(next)next->prev_size=block_size(tail);
  link_free(tail);
 }else b->size_flags=old|1;
}
WEAK void *memcpy(void *d,const void *s,size_t n){unsigned char *a=d;const unsigned char*b=s;for(size_t i=0;i<n;i++)a[i]=b[i];return d;}
WEAK void *memmove(void*d,const void*s,size_t n){unsigned char*a=d;const unsigned char*b=s;if(a<b)for(size_t i=0;i<n;i++)a[i]=b[i];else while(n){--n;a[n]=b[n];}return d;}
WEAK void *memset(void*d,int c,size_t n){unsigned char*a=d;for(size_t i=0;i<n;i++)a[i]=(unsigned char)c;return d;}
WEAK int memcmp(const void*a,const void*b,size_t n){const unsigned char*x=a,*y=b;for(size_t i=0;i<n;i++)if(x[i]!=y[i])return x[i]<y[i]?-1:1;return 0;}
WEAK size_t strlen(const char*s){size_t n=0;while(s[n])n++;return n;}
WEAK char *strchr(const char*s,int c){do{if(*s==(char)c)return (char*)s;}while(*s++);return 0;}
WEAK int strcmp(const char*a,const char*b){while(*a&&*a==*b){a++;b++;}return (unsigned char)*a-(unsigned char)*b;}
WEAK int strncmp(const char*a,const char*b,size_t n){while(n&&*a&&*a==*b){a++;b++;n--;}return n?(unsigned char)*a-(unsigned char)*b:0;}
WEAK void *malloc(size_t n){
 if(!n||n>sizeof(arena)-sizeof(Block))return 0;n=(n+15)&~(size_t)15;
 if(!heap_initialized){
  Block *first=(Block*)arena;first->size_flags=sizeof(arena)-sizeof(Block);
  first->prev_size=0;link_free(first);heap_initialized=1;
 }
 for(unsigned k=size_class(n);k<32;k++)for(Block *b=bins[k];b;b=b->next_free)
  if(block_size(b)>=n){unlink_free(b);use_block(b,n);return b+1;}
 return 0;
}
WEAK void free(void *p){
 if(!p)return;Block *b=(Block*)p-1;b->size_flags=block_size(b);
 Block *next=physical_next(b);
 if(next&&!(next->size_flags&1)){unlink_free(next);b->size_flags+=sizeof(Block)+block_size(next);}
 if((unsigned char*)b!=arena){
  Block *prev=(Block*)((unsigned char*)b-sizeof(Block)-b->prev_size);
  if(!(prev->size_flags&1)){unlink_free(prev);prev->size_flags+=sizeof(Block)+block_size(b);b=prev;}
 }
 next=physical_next(b);if(next)next->prev_size=block_size(b);link_free(b);
}
WEAK void *realloc(void *p,size_t n){
 if(!p)return malloc(n);if(!n){free(p);return 0;}
 if(n>sizeof(arena)-sizeof(Block))return 0;n=(n+15)&~(size_t)15;
 Block *b=(Block*)p-1;size_t old=block_size(b);if(n<=old)return p;
 Block *next=physical_next(b);
 if(next&&!(next->size_flags&1)&&old+sizeof(Block)+block_size(next)>=n){
  unlink_free(next);b->size_flags=(old+sizeof(Block)+block_size(next))|1;
  next=physical_next(b);if(next)next->prev_size=block_size(b);use_block(b,n);return p;
 }
 void *q=malloc(n);if(!q)return 0;memcpy(q,p,old);free(p);return q;
}
WEAK _Noreturn void abort(void){register unsigned a0 __asm__("a0")=99;register unsigned a7 __asm__("a7")=93;__asm__ volatile("ecall"::"r"(a0),"r"(a7):"memory");for(;;){}}
static void emit(char*b,size_t n,size_t*i,char c){if(*i+1<n)b[*i]=c;(*i)++;}
WEAK int vsnprintf(char*b,size_t n,const char*f,va_list ap){
 size_t pos=0;while(*f){if(*f!='%'){emit(b,n,&pos,*f++);continue;}f++;int plus=0,zero=0,left=0;
 while(*f=='+'||*f=='0'||*f=='-'){plus|=*f=='+';zero|=*f=='0';left|=*f=='-';f++;}
 int width=0;if(*f=='*'){width=va_arg(ap,int);f++;}else while(*f>='0'&&*f<='9')width=width*10+(*f++-'0');
 int precision=-1;if(*f=='.'){f++;precision=0;if(*f=='*'){precision=va_arg(ap,int);f++;}else while(*f>='0'&&*f<='9')precision=precision*10+(*f++-'0');}
 int length=0;while(*f=='l'){length++;f++;}char type=*f++;char tmp[80];int count=0;char sign=0;
 if(type=='s'){const char*s=va_arg(ap,const char*);int k=0;while(s[k]&&(precision<0||k<precision))k++;while(!left&&width>k){emit(b,n,&pos,' ');width--;}for(int i=0;i<k;i++)emit(b,n,&pos,s[i]);while(left&&width>k){emit(b,n,&pos,' ');width--;}continue;}
 if(type=='c'){emit(b,n,&pos,(char)va_arg(ap,int));continue;}if(type=='%'){emit(b,n,&pos,'%');continue;}
 uint64_t u;if(type=='d'||type=='i'){int64_t v=length>=2?va_arg(ap,long long):length?va_arg(ap,long):va_arg(ap,int);if(v<0){sign='-';u=0-(uint64_t)v;}else {u=(uint64_t)v;if(plus)sign='+';}}
 else if(type=='u'||type=='x'||type=='X')u=length>=2?va_arg(ap,unsigned long long):length?va_arg(ap,unsigned long):va_arg(ap,unsigned);
 else abort();
 unsigned base=(type=='x'||type=='X')?16:10;do{unsigned d=(unsigned)(u%base);u/=base;tmp[count++]=(char)(d<10?'0'+d:(type=='X'?'A':'a')+d-10);}while(u);
 int pad=width-count-(sign!=0);if(!left&&!zero)while(pad-->0)emit(b,n,&pos,' ');if(sign)emit(b,n,&pos,sign);if(!left&&zero)while(pad-->0)emit(b,n,&pos,'0');while(count)emit(b,n,&pos,tmp[--count]);if(left)while(pad-->0)emit(b,n,&pos,' ');
 }if(n)b[pos<n?pos:n-1]=0;return (int)pos;
}
WEAK int snprintf(char*b,size_t n,const char*f,...){va_list ap;va_start(ap,f);int z=vsnprintf(b,n,f,ap);va_end(ap);return z;}
WEAK int printf(const char*f,...){char b[512];va_list ap;va_start(ap,f);int z=vsnprintf(b,sizeof(b),f,ap);va_end(ap);target_write(b,(size_t)(z<511?z:511));return z;}
WEAK int puts(const char*s){target_write(s,strlen(s));target_write("\n",1);return 0;}
WEAK int putchar(int c){unsigned char b=(unsigned char)c;target_write(&b,1);return c;}
