# SPDX-License-Identifier: MIT
"""Independent identities and interval certificates for highprec.py."""
from fractions import Fraction
import importlib.util
import json
from pathlib import Path
import sys
import unittest
import mpmath as mp
from flint import arb, acb, ctx

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("xcal_highprec", ROOT / "tools/oracles/highprec.py")
hp = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = hp
spec.loader.exec_module(hp)


class CertifiedCalculus(unittest.TestCase):
    def check(self, result, reference):
        report = result.report
        d = report["requested_digits"]
        with ctx.workprec(max(report["working_precision_bits"] + 256, math_bits(d) + 512)):
            truth = reference()
            self.assertTrue(
                result.value.contains(truth),
                (
                    report["value"],
                    str(truth),
                    report["expression"] if "expression" in report else report["kind"],
                ),
            )
        lo, hi = Fraction(report["exact_lower_bound"]), Fraction(report["exact_upper_bound"])
        shown, error = Fraction(report["value"]), Fraction(report["absolute_error_bound"])
        self.assertLessEqual(max(abs(shown - lo), abs(shown - hi)), error)
        self.assertLessEqual(error, Fraction(1, 10**d))
        if lo * hi > 0:
            self.assertTrue(report["relative_certificate"])
            self.assertLessEqual(error / min(abs(lo), abs(hi)), Fraction(1, 10**d))

    def test_gaussian_at_50_100_200_512_digits(self):
        for digits in (50, 100, 200, 512):
            with self.subTest(digits=digits):
                r = hp.integrate("exp(-x*x)", 0, 1, digits)
                self.check(r, lambda: arb.pi().sqrt() * arb(1).erf() / 2)
                self.assertGreater(r.report["quadrature_calls"], 0)

    def test_fresnel_and_sine_integral(self):
        self.check(hp.integrate("sin(x*x)", 0, 2, 100), lambda: arb(2).fresnel_s(normalized=False))
        self.check(hp.integrate("sin(x)/x", 0, 10, 100), lambda: arb(10).si())
        self.check(hp.integrate("sinc(x)", 0, 10, 100), lambda: arb(10).si())

    def test_logarithmic_integral_and_pv_definition(self):
        self.check(hp.integrate("1/log(x)", 2, 10, 100), lambda: arb(10).li() - arb(2).li())
        r = hp.integrate("1/log(x)", 0, 2, 100, pv=["1"])
        self.check(r, lambda: arb(2).li())
        self.assertEqual(r.report["li_regularizations"], 1)
        self.assertGreater(r.report["quadrature_calls"], 0)

    def test_integrable_endpoint_transformations(self):
        self.check(hp.integrate("log(x)", 0, 1, 100), lambda: arb(-1))
        self.check(hp.integrate("1/sqrt(x)", 0, 1, 100), lambda: arb(2))
        self.check(hp.integrate("1/sqrt(1-x)", 0, 1, 100), lambda: arb(2))
        self.check(hp.integrate("x^(-2/3)", 0, 1, 100), lambda: arb(3))
        self.check(
            hp.integrate("exp(x)*log(x)", 0, 1, 100), lambda: arb.const_euler() - arb(1).ei()
        )
        self.check(hp.integrate("1/sqrt(abs(x))", -1, 1, 100), lambda: arb(4))

    def test_infinite_interval_tail_certificates(self):
        self.check(hp.integrate("exp(-x)", 0, "inf", 100), lambda: arb(1))
        self.check(hp.integrate("exp(-x*x)", "-inf", "inf", 100), lambda: arb.pi().sqrt())
        self.check(hp.integrate("1/(1+x*x)", "-inf", "inf", 100), lambda: arb.pi())
        self.check(hp.integrate("x^2*exp(-x)", 0, "inf", 100), lambda: arb(2))
        self.check(
            hp.integrate("exp(-2*x*x-3*x)", 0, "inf", 100),
            lambda: (arb(9) / 8).exp()
            * arb.pi().sqrt()
            * ((arb(3) / (2 * arb(2).sqrt())).erfc())
            / (2 * arb(2).sqrt()),
        )

    def test_generic_pv_simple_and_multiple_poles(self):
        self.check(hp.integrate("1/x", -1, 1, 100, pv=["0"]), lambda: arb(0))
        self.check(hp.integrate("1/x", -1, 2, 100, pv=["0"]), lambda: arb(2).log())
        self.check(hp.integrate("x/(x-1)", 0, 2, 100, pv=["1"]), lambda: arb(2))
        self.check(hp.integrate("1/(x*x-1)", -2, 2, 100, pv=["-1", "1"]), lambda: -arb(3).log())
        self.check(
            hp.integrate("exp(x)/x", -1, 1, 100, pv=["0"]), lambda: arb(1).ei() - arb(-1).ei()
        )

    def test_generic_removable_remainder_uses_derivative_integral(self):
        r = hp.integrate("sin(x)/(x-1)", 0, 2, 50, pv=["1"])
        self.check(r, lambda: 2 * arb(1).cos() * arb(1).si())
        self.assertGreater(r.report["quadrature_calls"], 1)

    def test_valid_odd_higher_order_pv(self):
        self.check(hp.integrate("1/x^3", -1, 2, 100, pv=["0"]), lambda: arb(3) / 8)
        self.check(hp.integrate("1/x^3", -1, 1, 100, pv=["0"]), lambda: arb(0))
        self.check(
            hp.integrate("1/x^3+1/x", -1, 2, 100, pv=["0"]), lambda: arb(3) / 8 + arb(2).log()
        )

    def test_explicit_symmetric_pv_at_infinity(self):
        self.check(hp.integrate("x/(1+x*x)", "-inf", "inf", 100, pv_infinity=True), lambda: arb(0))
        self.check(
            hp.integrate("1/x", "-inf", "inf", 100, pv=["0"], pv_infinity=True), lambda: arb(0)
        )
        with self.assertRaises(hp.DomainError):
            hp.integrate("x/(1+x*x)", "-inf", "inf", 30)

    def test_divergence_and_invalid_real_domains_rejected(self):
        for expr, a, b, pv in [
            ("1/x", 0, 1, ()),
            ("1/x", -1, 1, ()),
            ("1/x^2", -1, 1, ("0",)),
            ("exp(x)/x^3", -1, 1, ("0",)),
            ("log(-x)", 1, 2, ()),
            ("sqrt(-x)", 1, 2, ()),
        ]:
            with self.subTest(expr=expr):
                with self.assertRaises(hp.DomainError):
                    hp.integrate(expr, a, b, 30, pv=pv)
        with self.assertRaises(hp.DomainError):
            hp.root("1/x", -1, 1, 30)

    def test_requested_precision_and_cancellation_raise_working_precision(self):
        r = hp.integrate("(exp(1e-100*x)-1)/1e-100", 0, 1, 100)

        def reference():
            with ctx.workprec(1800):
                q = arb("1e-100")
                return (q.expm1() - q) / (q * q)

        self.check(r, reference)
        self.assertGreaterEqual(len(r.report["attempts"]), 2)
        self.assertGreater(r.report["working_precision_bits"], 700)

    def test_all_elementary_families_and_real_power_convention(self):
        cases = [
            ("sin(x)", "sin"),
            ("cos(x)", "cos"),
            ("tan(x)", "tan"),
            ("asin(x)", "asin"),
            ("acos(x)", "acos"),
            ("atan(x)", "atan"),
            ("sinh(x)", "sinh"),
            ("cosh(x)", "cosh"),
            ("tanh(x)", "tanh"),
            ("asinh(x)", "asinh"),
            ("atanh(x)", "atanh"),
            ("exp(x)", "exp"),
            ("log(x)", "log"),
        ]
        with ctx.workprec(512):
            x = arb("1/4")
            for expr, name in cases:
                v = hp.real_value(hp.eval_expr(hp.parse(expr), acb(x), True, hp.Work()))
                self.assertTrue(v.overlaps(getattr(x, name)()))
            for q in (-1, 0, 1):
                v = hp.real_value(hp.eval_expr(hp.parse("acot(x)"), acb(q), True, hp.Work()))
                self.assertTrue(v.overlaps(arb.pi() / 2 - arb(q).atan()))
            v = hp.real_value(hp.eval_expr(hp.parse("x^(1/3)"), acb(-8), True, hp.Work()))
            self.assertTrue(v.contains(-2))
            v = hp.real_value(hp.eval_expr(hp.parse("x^x"), acb(x), True, hp.Work()))
            self.assertTrue(v.overlaps(x**x))
        self.check(hp.integrate("sec(x)^2", 0, "1/4", 80), lambda: arb("1/4").tan())

    def test_safe_parser_never_executes_input(self):
        for expr in [
            "__import__('os').system('id')",
            "x.__class__",
            "[x for x in (1,2)]",
            "(lambda:x)()",
            "open('test')",
        ]:
            with self.assertRaises(hp.DomainError):
                hp.parse(expr)
        with self.assertRaises(hp.DomainError):
            hp.parse(0.1)

    def test_integral_function_report_matches_target_subtraction(self):
        f = hp.IntegralFunction("exp(-x*x)", 0, "1/2", digits=100)
        result = f("1")
        self.check(result, lambda: arb.pi().sqrt() * arb(1).erf() / 2 - arb("1/2"))
        self.assertTrue(result.report["value"].startswith("0.246824"))

    def test_generic_integral_defined_root(self):
        f = hp.IntegralFunction("exp(-x*x)", 0, "1/2")
        result = hp.root(f, 0, 1, 100)
        self.assertTrue(result.report["unique_on_initial_bracket"])
        self.assertEqual((result.report["left_sign"], result.report["right_sign"]), (-1, 1))
        self.assertGreater(result.report["quadrature_calls"], 0)
        with mp.workdps(160):
            r = mp.findroot(
                lambda x: mp.sqrt(mp.pi) * mp.erf(x) / 2 - mp.mpf("0.5"), ("0.5", "0.6")
            )
            q = Fraction(str(r))
        self.assertLess(Fraction(result.report["exact_lower_bound"]), q)
        self.assertGreater(Fraction(result.report["exact_upper_bound"]), q)

    def test_li_root_100_200_512_digits_independent_oracles(self):
        for digits in (100, 200, 512):
            with self.subTest(digits=digits):
                result = hp.root("li(x)", "1.1", "2", digits)
                self.assertTrue(result.report["unique_on_initial_bracket"])
                self.assertEqual((result.report["left_sign"], result.report["right_sign"]), (-1, 1))
                self.assertGreater(result.report["li_regularizations"], 0)
                self.assertGreater(result.report["quadrature_calls"], 0)
                lo, hi = Fraction(result.report["exact_lower_bound"]), Fraction(
                    result.report["exact_upper_bound"]
                )
                with ctx.workprec(result.report["working_precision_bits"] + 512):
                    self.assertTrue(hp.aq(lo).li() < 0)
                    self.assertTrue(hp.aq(hi).li() > 0)
                with mp.workdps(digits + 90):
                    q = Fraction(str(mp.findroot(lambda x: mp.li(x), ("1.4", "1.5"))))
                self.assertLess(lo, q)
                self.assertGreater(hi, q)

    def test_original_expression_guards_survive_derivative_simplification(self):
        for expr in (
            "atan(tan(x))",
            "atan(tan(x))+1/10",
            "atan(tan(x))+x/100",
            "(x*x-1)/(x-1)-2",
            "exp(log(x))",
        ):
            lo, hi = (
                (1, 2)
                if expr.startswith("atan")
                else ((0, 2) if expr.startswith("(x") else (-1, 1))
            )
            with self.subTest(expr=expr):
                with self.assertRaises(hp.CalculusError):
                    hp.root(expr, lo, hi, 20, max_attempts=2)

    def test_original_endpoint_balls_do_not_expand_requested_bracket(self):
        for expr, lo, hi in [
            ("x*x-2", "sqrt(2)+1e-100", 2),
            ("x-pi", "pi+1e-100", 4),
            ("sin(x)", "pi+1e-100", 4),
        ]:
            with self.subTest(expr=expr):
                with self.assertRaises(hp.CertificationError):
                    hp.root(expr, lo, hi, 20, max_attempts=1)
                with self.assertRaises(hp.DomainError):
                    hp.root(expr, lo, hi, 20)

        with self.assertRaises(hp.CalculusError):
            hp.root("0", "sqrt(2)+1e-100", "sqrt(2)", 20, max_attempts=1)
        with self.assertRaises(hp.DomainError):
            hp.root("0", "sqrt(2)+1e-100", "sqrt(2)", 20)

    def test_root_at_uncertain_symbolic_midpoint(self):
        result = hp.root("cos(x)", 0, "pi", 100)
        self.check(result, lambda: arb.pi() / 2)
        self.assertTrue(result.report["original_expression_domain_checked"])

    def test_original_primitive_domains_before_integration_simplification(self):
        cases = [
            ("exp(log(x))", -2, -1, {}),
            ("log(-1)-log(-1)", 0, 1, {}),
            ("log(x)-log(x)", -2, -1, {}),
            ("sqrt(x)^2", -2, -1, {}),
            ("log(x)/log(x)", -2, -1, {}),
            ("0*log(x)", -2, -1, {}),
            ("log(-1)-log(-1)+exp(-x)", 0, "inf", {}),
            ("log(x)-log(x)+1/x", -1, 1, {"pv": ["0"]}),
            ("0*log((x-1/5)*(x-2/5))", 0, 1, {}),
        ]
        for expr, a, b, kwargs in cases:
            with self.subTest(expr=expr):
                with self.assertRaises(hp.CalculusError):
                    hp.integrate(expr, a, b, 30, max_attempts=1, **kwargs)
        with self.assertRaises(hp.CalculusError):
            hp.integrate("x", "exp(log(-1))", 0, 30)
        with self.assertRaises(hp.CalculusError):
            hp.root("exp(log(x))", -2, -1, 30, integral_a=-2, target=-1)
        for target in ("sqrt(-1)^2", "0*log(-1)", "x"):
            with self.assertRaises(hp.CalculusError):
                hp.IntegralFunction("x", 0, target, digits=30)(1)
        # Domain proof does not reject isolated holes in a.e. integration.
        self.check(hp.integrate("(x*x-1)/(x-1)", 0, 2, 50), lambda: arb(4))
        self.check(hp.integrate("log(x)/log(x)", 0, 2, 50), lambda: arb(2))

    def test_reversed_intervals(self):
        self.check(hp.integrate("exp(-x*x)", 1, 0, 80), lambda: -arb.pi().sqrt() * arb(1).erf() / 2)
        self.check(hp.integrate("1/x", 2, -1, 80, pv=["0"]), lambda: -arb(2).log())


def math_bits(d):
    return (d * 3322 + 999) // 1000


if __name__ == "__main__":
    unittest.main()
