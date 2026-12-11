/* SPDX-License-Identifier: MIT */
#include "xcal.h"
#include "target_io.h"
#include <stdint.h>
#ifndef BENCH_KIND
#define BENCH_KIND 0
#endif
#ifndef BENCH_COUNT
#define BENCH_COUNT 256
#endif
volatile uint32_t input_seed = 0x95c24b17u;
volatile int32_t ftc_inputs[3] = {144 * 65536, 36 * 65536, 3 * 65536};
uint32_t results[8];
static uint32_t random32(uint32_t *s) {
    uint32_t x = *s;
    x ^= x << 13;
    x ^= x >> 17;
    x ^= x << 5;
    return *s = x;
}
int main(void) {
    uint32_t rng = input_seed, checksum = 0;
    int64_t sum = 0;
    for (unsigned i = 0; i < BENCH_COUNT; ++i) {
        int32_t a = (int32_t)random32(&rng), b = (int32_t)random32(&rng),
                c = (int32_t)random32(&rng);
        uint32_t out;
#if BENCH_KIND == 0
        /* Generic multiply-add: full-width signs and saturation endpoints. */
        out = (uint32_t)xcal_mac(a, b, c, XCAL_Q16);
#elif BENCH_KIND == 1
        out = (uint32_t)xcal_diff(a, b, c, XCAL_Q16);
#elif BENCH_KIND == 2
        out = (uint32_t)xcal_trap(a, b, c, XCAL_Q16);
#elif BENCH_KIND == 3
        out = xcal_sqrt((uint32_t)a, XCAL_Q16);
#elif BENCH_KIND == 4
#if XCAL_NATIVE
        out = xcal_sqrt((uint32_t)a, XCAL_Q16);
#else
        out = xcal_newton_sqrt((uint32_t)a, XCAL_Q16);
#endif
#elif BENCH_KIND == 5
        /* Arbitrary dense degree-eight polynomial and AD, bounded sample x. */
        const int32_t co[9] = {1200, -3200, 7400, 15000, -20000, 33000, -65000, 17000, 50000};
        int32_t x = (a >> 17), p = co[0], d = 0;
        for (unsigned j = 1; j < 9; ++j) {
            d = xcal_mac(d, x, p, XCAL_Q16);
            p = xcal_mac(p, x, co[j], XCAL_Q16);
        }
        out = (uint32_t)p ^ ((uint32_t)d << 1);
#elif BENCH_KIND == 6
        /* Function evaluation + nonuniform quadrature, including accumulation. */
        int32_t x = (int32_t)(i * 128), h = (int32_t)(64 + (random32(&rng) & 127));
        int32_t y0 = xcal_mac(x, x, 65536, XCAL_Q16);
        int32_t y1 = xcal_mac(x + h, x + h, 65536, XCAL_Q16);
        int32_t area = xcal_trap(y0, y1, h, XCAL_Q16);
        sum += area;
        out = (uint32_t)sum;
#elif BENCH_KIND == 7
        /* The screenshot's FTC expression with runtime-loaded arguments. */
        int32_t hi = ftc_inputs[0], lo = ftc_inputs[1], u = ftc_inputs[2];
        int32_t first =
            (int32_t)xcal_sqrt((uint32_t)hi, XCAL_Q16) - (int32_t)xcal_sqrt((uint32_t)lo, XCAL_Q16);
        int32_t second = xcal_mac(u, u, 0, XCAL_Q16);
        out = (uint32_t)((first + second) / 3);
#elif BENCH_KIND == 8
        uint64_t limb_product = xcal_umac64((uint32_t)a, (uint32_t)b, (uint32_t)c);
        out = (uint32_t)limb_product ^ (uint32_t)(limb_product >> 32);
#else
#error unsupported BENCH_KIND
#endif
        checksum = (checksum << 5) | (checksum >> 27);
        checksum ^= out;
        results[3] = out;
    }
    results[0] = 0x5843414cu;
    results[1] = BENCH_KIND;
    results[2] = checksum;
    results[4] = (uint32_t)sum;
    results[5] = (uint32_t)((uint64_t)sum >> 32);
    results[6] = BENCH_COUNT;
    results[7] = rng;
    return target_write(results, sizeof(results)) == (long)sizeof(results) ? 0 : 1;
}
