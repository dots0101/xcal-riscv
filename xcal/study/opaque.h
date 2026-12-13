/* Compiled opaque mathematical callbacks for FLINT acb_calc_integrate.
 * All functions are evaluated on the live argument. No primitives. */
#define START(n)                                                                                   \
    static int fun##n(acb_ptr y, const acb_t x, void *arg, slong order, slong p) {                 \
        (void)arg;                                                                                 \
        if (order > 1)                                                                             \
            return 1;                                                                              \
        acb_t a, b;                                                                                \
        acb_init(a);                                                                               \
        acb_init(b);
#define END                                                                                        \
    acb_clear(a);                                                                                  \
    acb_clear(b);                                                                                  \
    return 0;                                                                                      \
    }
START(0)
    acb_sin(a, x, p);
    acb_sqr(b, x, p);
    acb_div_ui(b, b, 3, p);
    acb_add(a, a, b, p);
    acb_exp(y, a, p);
END
START(1)
    acb_sqr(b, x, p);
    acb_mul_ui(a, b, 5, p);
    acb_exp(y, x, p);
    acb_add(a, a, y, p);
    acb_cos(a, a, p);
    acb_add_ui(b, b, 2, p);
    acb_div(y, a, b, p);
END
START(2)
    acb_sqr(a, x, p);
    acb_mul_ui(b, x, 13, p);
    acb_add(b, b, a, p);
    acb_sin(b, b, p);
    acb_neg(a, a);
    acb_exp(a, a, p);
    acb_mul(y, a, b, p);
END
START(3)
    acb_sqr(a, x, p);
    acb_sin(a, a, p);
    acb_add(a, a, x, p);
    acb_add_ui(a, a, 2, p);
    acb_log_analytic(a, a, order != 0, p);
    acb_neg(b, x);
    acb_exp(b, b, p);
    acb_mul(y, a, b, p);
END
START(4)
    acb_sqr(a, x, p);
    acb_sin(b, x, p);
    acb_add(b, b, a, p);
    acb_add_ui(b, b, 1, p);
    acb_sqrt_analytic(b, b, order != 0, p);
    acb_cos(a, a, p);
    acb_mul(y, a, b, p);
END
START(5)
    acb_sqr(a, x, p);
    acb_mul_ui(a, a, 20, p);
    acb_mul_ui(b, x, 3, p);
    acb_cos(b, b, p);
    acb_add(a, a, b, p);
    acb_sin(y, a, p);
END
START(6)
    acb_sin(a, x, p);
    acb_exp(a, a, p);
    acb_mul_2exp_si(b, x, 3);
    acb_sub_ui(b, b, 3, p);
    acb_mul_2exp_si(b, b, -3);
    acb_sqr(b, b, p);
    acb_mul_ui(b, b, 100, p);
    acb_add_ui(b, b, 1, p);
    acb_div(y, a, b, p);
END
START(7)
    acb_mul_ui(a, x, 4, p);
    acb_sin(a, a, p);
    acb_add(a, a, x, p);
    acb_add_ui(a, a, 2, p);
    acb_inv(y, a, p);
END
#undef START
#undef END
