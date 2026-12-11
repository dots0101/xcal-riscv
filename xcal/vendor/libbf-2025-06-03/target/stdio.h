/* SPDX-License-Identifier: MIT */
#ifndef XC_MP_STDIO_H
#define XC_MP_STDIO_H
#include <stddef.h>
#include <stdarg.h>
int printf(const char*,...);int snprintf(char*,size_t,const char*,...);int vsnprintf(char*,size_t,const char*,va_list);int puts(const char*);
int putchar(int);
#endif
