/* SPDX-License-Identifier: MIT */
#ifndef XC_MP_ASSERT_H
#define XC_MP_ASSERT_H
#include <stdlib.h>
#define assert(x) ((x)?(void)0:abort())
#endif
