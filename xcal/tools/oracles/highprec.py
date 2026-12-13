#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""Independent FLINT enclosures used by the native-library test suite.

The expression parser accepts a fixed AST grammar. Its results serve as
reference bounds for separately executed host and RV32 Xcal programs.
"""
from __future__ import annotations
import argparse
import ast
from dataclasses import dataclass
from fractions import Fraction
import json
import math
from pathlib import Path
import time
import flint
from flint import acb, arb, ctx, fmpq
import sympy as sp

X = sp.Symbol("x", real=True)
T = sp.Symbol("t", real=True)


class CalculusError(ValueError):
    pass


class DomainError(CalculusError):
    pass


class CertificationError(CalculusError):
    pass


FUNCS = {
    n: getattr(sp, n)
    for n in (
        "sin",
        "cos",
        "tan",
        "cot",
        "sec",
        "csc",
        "asin",
        "acos",
        "atan",
        "acot",
        "asec",
        "acsc",
        "sinh",
        "cosh",
        "tanh",
        "coth",
        "sech",
        "csch",
        "asinh",
        "acosh",
        "atanh",
        "acoth",
        "asech",
        "acsch",
        "exp",
        "log",
        "sqrt",
        "Abs",
        "sign",
        "erf",
        "li",
    )
}
FUNCS.update(
    {
        "abs": sp.Abs,
        "ln": sp.log,
        "pow": lambda a, b: a**b,
        "root": lambda a, n: sp.real_root(a, n),
        "cbrt": lambda a: sp.real_root(a, 3),
        "acot": lambda a: sp.pi / 2 - sp.atan(a),
        "log2": lambda a: sp.log(a) / sp.log(2),
        "log10": lambda a: sp.log(a) / sp.log(10),
        "log1p": lambda a: sp.log(1 + a),
        "expm1": lambda a: sp.exp(a) - 1,
        "sinc": sp.sinc,
        "exprel": sp.Function("exprel"),
    }
)


def parse(text, variable=X, preserve=False):
    """Construct a SymPy tree from validated AST nodes only; decimals stay exact."""
    if isinstance(text, sp.Basic):
        return text
    if isinstance(text, Fraction):
        return sp.Rational(text.numerator, text.denominator)
    if isinstance(text, int):
        return sp.Integer(text)
    if isinstance(text, float):
        raise DomainError("pass decimal inputs as strings, not binary floats")
    source = str(text).replace("^", "**")
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError as e:
        raise DomainError("invalid expression syntax") from e

    def walk(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, float):
            token = ast.get_source_segment(source, n).replace("_", "")
            return sp.Rational(token)
        if isinstance(n, ast.Name):
            if n.id in ("x", "t"):
                return variable
            if n.id == "pi":
                return sp.pi
            if n.id in ("e", "E"):
                return sp.E
            if n.id in ("gamma", "EulerGamma"):
                return sp.EulerGamma
            if n.id in ("inf", "oo"):
                return sp.oo
            raise DomainError("unknown name: " + n.id)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
            a = walk(n.operand)
            return sp.Mul(-1, a, evaluate=not preserve) if isinstance(n.op, ast.USub) else a
        if isinstance(n, ast.BinOp):
            a, b = walk(n.left), walk(n.right)
            if isinstance(n.op, ast.Add):
                return sp.Add(a, b, evaluate=not preserve)
            if isinstance(n.op, ast.Sub):
                return sp.Add(a, sp.Mul(-1, b, evaluate=not preserve), evaluate=not preserve)
            if isinstance(n.op, ast.Mult):
                return sp.Mul(a, b, evaluate=not preserve)
            if isinstance(n.op, ast.Div):
                return sp.Mul(a, sp.Pow(b, -1, evaluate=not preserve), evaluate=not preserve)
            if isinstance(n.op, ast.Pow):
                return sp.Pow(a, b, evaluate=not preserve)
        if (
            isinstance(n, ast.Call)
            and isinstance(n.func, ast.Name)
            and n.func.id in FUNCS
            and not n.keywords
        ):
            try:
                args = [walk(a) for a in n.args]
                if preserve:
                    return guarded_call(n.func.id, args)
                return FUNCS[n.func.id](*args)
            except Exception as e:
                raise DomainError("invalid function arguments: " + n.func.id) from e
        raise DomainError(
            "unsupported syntax; only scalar arithmetic and listed functions are permitted"
        )

    return walk(tree.body)


def guarded_call(name, args):
    """Preserve input domains before SymPy can simplify away their guards."""

    def add(a, b):
        return sp.Add(a, b, evaluate=False)

    def mul(a, b):
        return sp.Mul(a, b, evaluate=False)

    def power(a, b):
        return sp.Pow(a, b, evaluate=False)

    if name == "pow":
        return power(*args)
    if name == "sqrt":
        return power(args[0], sp.Rational(1, 2))
    if name in ("root", "cbrt"):
        n = sp.Integer(3) if name == "cbrt" else args[1]
        if n.is_Integer is not True or n <= 0:
            raise DomainError("root degree must be a positive integer")
        return power(args[0], sp.Rational(1, int(n)))
    if name in ("log2", "log10"):
        base = 2 if name == "log2" else 10
        return mul(sp.log(args[0], evaluate=False), power(sp.log(base, evaluate=False), -1))
    if name == "log1p":
        return sp.log(add(1, args[0]), evaluate=False)
    if name == "expm1":
        return add(sp.exp(args[0], evaluate=False), -1)
    if name == "acot":
        return add(sp.pi / 2, mul(-1, sp.atan(args[0], evaluate=False)))
    if name in ("log", "ln") and len(args) == 2:
        return mul(sp.log(args[0], evaluate=False), power(sp.log(args[1], evaluate=False), -1))
    return FUNCS[name](*args, evaluate=False)


def primitive_conditions(expr):
    """Real-domain obligations from EVERY original subexpression, before algebra."""
    conditions = []

    def walk(node):
        for arg in node.args:
            walk(arg)
        if node.is_Pow:
            base, p = node.args
            base = sp.simplify(base)
            p = sp.simplify(p)
            if p.is_Integer:
                if p < 0:
                    conditions.append(sp.Ne(base, 0))
            elif p.is_Rational:
                if int(p.q) % 2 == 0:
                    conditions.append(base >= 0 if p > 0 else base > 0)
                elif p < 0:
                    conditions.append(sp.Ne(base, 0))
            else:
                conditions.append(base > 0)
            return
        name = node.func.__name__
        if not node.args:
            return
        a = sp.simplify(node.args[0])
        if name == "log":
            conditions.append(a > 0)
        elif name in ("asin", "acos"):
            conditions.extend((a >= -1, a <= 1))
        elif name == "acosh":
            conditions.append(a >= 1)
        elif name == "atanh":
            conditions.extend((a > -1, a < 1))
        elif name in ("asec", "acsc"):
            conditions.append(sp.Abs(a) >= 1)
        elif name == "asech":
            conditions.extend((a > 0, a <= 1))
        elif name == "acsch":
            conditions.append(sp.Ne(a, 0))
        elif name == "acoth":
            conditions.append(sp.Abs(a) > 1)
        elif name in ("tan", "sec"):
            conditions.append(sp.Ne(sp.cos(a), 0))
        elif name in ("cot", "csc"):
            conditions.append(sp.Ne(sp.sin(a), 0))
        elif name in ("coth", "csch"):
            conditions.append(sp.Ne(sp.sinh(a), 0))
        elif name == "li":
            conditions.extend((a > 0, sp.Ne(a, 1)))

    walk(expr)
    return list(dict.fromkeys(conditions))


def _countable_set(value):
    if value is sp.S.EmptySet or isinstance(value, sp.FiniteSet):
        return True
    if isinstance(value, sp.Union):
        return all(_countable_set(a) for a in value.args)
    if isinstance(value, sp.ImageSet):
        return all(s in (sp.S.Integers, sp.S.Naturals, sp.S.Naturals0) for s in value.base_sets)
    return False


class DomainGuard:
    """Prove real-domain obligations a.e. on the ORIGINAL integration path.

    Exact symbolic sets are preferred. For inequalities the fallback is a
    rigorous interval bound, never sampling. Isolated/countable zero sets of
    denominators may be omitted by integration, but open undefined regions may
    not. Integration/regularization must separately establish convergence.
    """

    def __init__(self, expr):
        self.expr = expr
        self.conditions = primitive_conditions(expr)
        self.sets = {}

    def validate(self, a, b, work, allow_isolated=True):
        if not self.conditions:
            return
        if any(c is sp.S.false for c in self.conditions):
            raise DomainError(
                "an original subexpression is undefined over the requested real domain"
            )
        a, b = sp.simplify(parse(a)), sp.simplify(parse(b))
        if a == b:
            return
        try:
            region = sp.Interval(a, b) if a < b else sp.Interval(b, a)
        except TypeError:
            raise CertificationError("cannot establish original domain interval order")
        for condition in self.conditions:
            if condition is sp.S.true:
                continue
            if condition is sp.S.false:
                raise DomainError(
                    "an original subexpression is undefined over the requested real domain"
                )
            if condition not in self.sets:
                try:
                    if isinstance(condition, sp.Unequality):
                        zeros = sp.solveset(condition.lhs - condition.rhs, X, domain=sp.S.Reals)
                        self.sets[condition] = ("zeros", zeros)
                    else:
                        self.sets[condition] = (
                            "allowed",
                            sp.solve_univariate_inequality(condition, X, relational=False),
                        )
                except (NotImplementedError, ValueError, TypeError):
                    self.sets[condition] = ("unknown", None)
            kind, domain = self.sets[condition]
            if kind == "zeros":
                missing = sp.Intersection(region, domain)
                if domain is sp.S.EmptySet or missing is sp.S.EmptySet:
                    continue
                if allow_isolated and _countable_set(domain):
                    continue
            elif kind == "allowed":
                missing = sp.Complement(region, domain)
                if missing is sp.S.EmptySet or missing.is_empty is True:
                    continue
                if allow_isolated and _countable_set(missing):
                    continue
            else:
                missing = None
            if isinstance(missing, sp.Interval) and missing.measure.is_positive is True:
                raise DomainError(
                    "an original subexpression is undefined on a nonempty real interval: "
                    + str(condition)
                )
            if isinstance(missing, sp.Union) and any(
                isinstance(part, sp.Interval) and part.measure.is_positive is True
                for part in missing.args
            ):
                raise DomainError(
                    "an original subexpression is undefined on a nonempty real interval: "
                    + str(condition)
                )
            # A finite interval enclosure can prove conditions the global symbolic
            # inequality solver cannot solve (e.g. log(2+sin(exp(x)))).
            if a not in (sp.oo, -sp.oo) and b not in (sp.oo, -sp.oo):
                av, bv = endpoint(a, work), endpoint(b, work)
                lower = min(bounds(av)[0], bounds(bv)[0])
                upper = max(bounds(av)[1], bounds(bv)[1])
                z = acb(ball(lower, upper))
                difference = sp.simplify(condition.lhs - condition.rhs)
                v = eval_expr(difference, z, False, work)
                if v.is_finite() and v.imag.is_zero():
                    r = v.real
                    if isinstance(condition, sp.StrictGreaterThan) and r > 0:
                        continue
                    if isinstance(condition, sp.GreaterThan) and r >= 0:
                        continue
                    if isinstance(condition, sp.StrictLessThan) and r < 0:
                        continue
                    if isinstance(condition, sp.LessThan) and r <= 0:
                        continue
                    if isinstance(condition, sp.Unequality) and not r.contains(0):
                        continue
            raise CertificationError(
                "could not prove original real-domain obligation on this interval: "
                + str(condition)
            )


def validate_constant_domain(expr):
    for condition in primitive_conditions(expr):
        if condition is sp.S.false:
            raise DomainError("endpoint contains an undefined real subexpression")
        if condition is not sp.S.true:
            simplified = sp.simplify(condition)
            if simplified is not sp.S.true:
                raise CertificationError(
                    "endpoint real-domain condition is not proved: " + str(condition)
                )


def aq(q):
    q = Fraction(q)
    return arb(fmpq(q.numerator, q.denominator))


def exact(a):
    m, e = a.man_exp()
    m, e = int(m), int(e)
    return Fraction(m * (1 << e), 1) if e >= 0 else Fraction(m, 1 << (-e))


def bounds(a):
    m, r = exact(a.mid()), exact(a.rad())
    return m - r, m + r


def ball(lo, hi):
    return arb(aq((lo + hi) / 2), aq((hi - lo) / 2))


def ratstr(q):
    return str(q.numerator) if q.denominator == 1 else f"{q.numerator}/{q.denominator}"


def floorlog10(q):
    q = abs(q)
    if not q:
        return 0
    k = len(str(q.numerator)) - len(str(q.denominator))
    while q < Fraction(10) ** k:
        k -= 1
    while q >= Fraction(10) ** (k + 1):
        k += 1
    return k


def decimal(q, places, rounding="nearest"):
    scale = 10**places
    z = q * scale
    n = (
        round(z)
        if rounding == "nearest"
        else (
            z.numerator // z.denominator
            if rounding == "down"
            else -((-z.numerator) // z.denominator)
        )
    )
    sign = "-" if n < 0 else ""
    s = str(abs(n)).rjust(places + 1, "0")
    return sign + (s[:-places] + "." + s[-places:] if places else s)


def certificate(value, digits, kind="integral", extra=None):
    if not value.is_finite():
        raise CertificationError("non-finite enclosure")
    lo, hi = bounds(value)
    mid = (lo + hi) / 2
    rad = (hi - lo) / 2
    places = digits + max(0, -floorlog10(mid)) + 5
    shown = decimal(mid, places)
    err = rad + abs(Fraction(shown) - mid)
    target = Fraction(1, 10**digits)
    lower_abs = min(abs(lo), abs(hi)) if lo * hi > 0 else Fraction(0)
    relative = err / lower_abs if lower_abs else None
    good = err <= target and (relative is None or relative <= target)
    if not good:
        return None
    report = {
        "status": "certified",
        "kind": kind,
        "requested_digits": digits,
        "value": shown,
        "absolute_error_bound": ratstr(err),
        "absolute_error_bound_decimal": decimal(err, max(places, digits + 10), "up"),
        "relative_error_bound": None if relative is None else ratstr(relative),
        "relative_certificate": relative is not None,
        "exact_lower_bound": ratstr(lo),
        "exact_upper_bound": ratstr(hi),
        "lower": decimal(lo, places, "down"),
        "upper": decimal(hi, places, "up"),
        "working_precision_bits": ctx.prec,
        "engine": f"python-flint {flint.__version__}; FLINT {flint.__FLINT_VERSION__}",
        "guarantee": "Returned decimal absolute error <= 10^(-digits), and relative error <= 10^(-digits) when the enclosure excludes zero. Exact rational bounds include all arithmetic, quadrature and decimal conversion error.",
    }
    if extra:
        report.update(extra)
    return CertifiedResult(value, report)


@dataclass
class CertifiedResult:
    value: arb
    report: dict

    def to_json(self):
        return json.dumps(self.report, indent=2)


@dataclass
class Work:
    eval_limit: int = 100000
    calls: int = 0
    evaluations: int = 0
    li_regularizations: int = 0
    domain_check: bool = False

    def quad(self, fun, a, b):
        self.calls += 1

        def cb(z, analytic):
            self.evaluations += 1
            return fun(z, bool(analytic))

        tol = arb((1, -ctx.prec + 16))
        return acb.integral(
            cb,
            a,
            b,
            rel_tol=tol,
            abs_tol=tol,
            eval_limit=self.eval_limit,
            depth_limit=max(128, ctx.prec * 3),
            use_heap=True,
        )


def nan():
    return acb("nan")


def branch_ok(z, name):
    if name in ("asin", "acos", "atanh"):
        return not (z.imag.contains(0) and (z.real.lower() <= -1 or z.real.upper() >= 1))
    if name in ("atan", "asinh"):
        return not (z.real.contains(0) and (z.imag.lower() <= -1 or z.imag.upper() >= 1))
    if name == "acosh":
        return not (z.imag.contains(0) and z.real.lower() <= 1)
    return True


def real_power(a, p, analytic):
    if isinstance(p, sp.Basic) and p.is_Integer:
        return a ** int(p)
    exponent = acb(arb(str(p))) if isinstance(p, sp.Basic) and p.is_Rational else p
    if getattr(p, "is_Rational", False) and int(p.q) % 2:
        if a.real.upper() < 0:
            return (-1 if int(p.p) % 2 else 1) * (-a).pow(exponent, analytic=analytic)
        if not analytic and a.imag.is_zero() and a.real.contains(0) and p > 0:
            lo, hi = bounds(a.real)

            def endpoint(v):
                return (-1 if v < 0 and int(p.p) % 2 else 1) * abs(aq(v)) ** arb(str(p))

            left, right = endpoint(lo), endpoint(hi)
            vals = [left.lower(), left.upper(), right.lower(), right.upper(), arb(0)]
            return acb(ball(min(exact(v) for v in vals), max(exact(v) for v in vals)))
    return a.pow(exponent, analytic=analytic)


def eval_expr(expr, z, analytic, work):
    if expr == X:
        return z
    if expr.is_Rational:
        return acb(arb(str(expr)))
    if expr == sp.pi:
        return acb(arb.pi())
    if expr == sp.E:
        return acb(1).exp()
    if expr == sp.EulerGamma:
        return acb(arb.const_euler())
    if expr.is_Add:
        r = acb(0)
        for a in expr.args:
            r += eval_expr(a, z, analytic, work)
        return r
    if expr.is_Mul:
        r = acb(1)
        for a in expr.args:
            r *= eval_expr(a, z, analytic, work)
        return r
    if expr.is_Pow:
        a, p = expr.args
        v = eval_expr(a, z, analytic, work)
        return real_power(v, p if p.is_Rational else eval_expr(p, z, analytic, work), analytic)
    name = expr.func.__name__
    args = [eval_expr(a, z, analytic, work) for a in expr.args]
    if len(args) != 1:
        raise DomainError("unsupported function arity: " + name)
    a = args[0]
    if name == "log":
        return a.log(analytic=analytic)
    if name == "Abs":
        return a.real_abs(analytic=analytic)
    if name == "sign":
        return a.real_sgn(analytic=analytic)
    if name == "sinc":
        return a.sinc()
    if name == "exprel":
        return a.hypgeom_1f1(1, 2)
    if name == "erf":
        if work.domain_check:
            segment = acb(arb("0.5", "0.5")) * a
            return 2 / arb.pi().sqrt() * a * (-segment * segment).exp()
        return 2 / arb.pi().sqrt() * work.quad(lambda t, flag: (-t * t).exp(), 0, a)
    if name == "li":
        work.li_regularizations += 1
        u = a.log(analytic=analytic)
        if not u.is_finite():
            return nan()
        if u.real.lower() > 0:
            logu = u.log(analytic=analytic)
        elif u.real.upper() < 0:
            logu = (-u).log(analytic=analytic)
        else:
            return nan()
        if work.domain_check:
            segment = acb(arb("0.5", "0.5")) * u
            return acb(arb.const_euler()) + logu + u * segment.hypgeom_1f1(1, 2)
        return (
            acb(arb.const_euler())
            + logu
            + work.quad(lambda t, flag: t.hypgeom_1f1(1, 2), acb(0), u)
        )
    if name in ("asec", "acsc", "acot", "asech", "acsch", "acoth"):
        base = {
            "asec": "acos",
            "acsc": "asin",
            "acot": "atan",
            "asech": "acosh",
            "acsch": "asinh",
            "acoth": "atanh",
        }[name]
        a = 1 / a
        if analytic and not branch_ok(a, base):
            return nan()
        return getattr(a, base)()
    if analytic and not branch_ok(a, name):
        return nan()
    # acb.atanh can attach a tiny imaginary radius to a real input. The real
    # Arb operation proves the range real when its entire input is in (-1,1).
    if name == "atanh" and a.imag.is_zero() and a.real > -1 and a.real < 1:
        return acb(a.real.atanh())
    method = getattr(a, name, None)
    if method is None:
        raise DomainError("unsupported elementary function: " + name)
    return method()


def stable_expr(expr):
    """Recognize entire removable quotients, then algebraically cancel rational factors."""
    expr = sp.cancel(expr)
    for arg in list(sp.preorder_traversal(expr)):
        if arg.is_Mul:
            num, den = sp.fraction(arg)
            if den != 1:
                if num.has(sp.sin) and sp.simplify(num - sp.sin(den)) == 0:
                    expr = expr.xreplace({arg: sp.sinc(den)})
                elif num.has(sp.exp) and sp.simplify(num - (sp.exp(den) - 1)) == 0:
                    expr = expr.xreplace({arg: sp.Function("exprel")(den)})
    return expr


class Evaluator:
    def __init__(self, expr, work, removables=()):
        self.expr = stable_expr(parse(expr))
        self.work = work
        self.removables = []
        num, den = sp.fraction(sp.cancel(self.expr))
        for c in removables:
            c = parse(c)
            if sp.simplify(den.subs(X, c)) != 0:
                continue
            m = 0
            d = den
            while sp.simplify(d.subs(X, c)) == 0 and m < 32:
                m += 1
                d = sp.diff(d, X)
            if not m or m >= 32:
                continue
            if any(sp.simplify(sp.diff(num, X, j).subs(X, c)) != 0 for j in range(m)):
                continue
            reduced = sp.cancel(den / (X - c) ** m)
            deriv = sp.diff(num, X, m)
            self.removables.append((c, m, reduced, deriv))

    def __call__(self, z, analytic=False):
        v = eval_expr(self.expr, z, analytic, self.work)
        if v.is_finite():
            return v
        for c, m, den, deriv in self.removables:
            cc = eval_expr(c, acb(0), False, self.work)
            if not z.contains(cc):
                continue
            divisor = eval_expr(den, z, analytic, self.work)
            if not divisor.is_finite() or divisor.contains(0):
                continue
            value = self.work.quad(
                lambda s, flag: (1 - s) ** (m - 1)
                * eval_expr(deriv, cc + s * (z - cc), analytic or flag, self.work),
                0,
                1,
            )
            return value / (math.factorial(m - 1) * divisor)
        return v


def real_value(v, where="value"):
    if not v.is_finite():
        raise DomainError(
            where + " is not finite (pole, undefined expression, or unresolved domain)"
        )
    if not v.imag.is_zero():
        raise DomainError(where + " is not certified real on the requested domain")
    return v.real


def endpoint(text, work):
    original = parse(text, preserve=True)
    validate_constant_domain(original)
    expr = parse(text)
    if expr in (sp.oo, -sp.oo):
        return expr
    if X in expr.free_symbols:
        raise DomainError("endpoint cannot depend on x")
    return real_value(eval_expr(expr, acb(0), False, work), "endpoint")


def xlogabs(z, analytic):
    if z.real.lower() > 0:
        return z * z.log(analytic=analytic)
    if z.real.upper() < 0:
        return z * (-z).log(analytic=analytic)
    if analytic or not z.imag.is_zero():
        return nan()
    r = z.real.abs_upper()
    if r.is_zero():
        return acb(0)
    inv_e = arb(-1).exp()
    magnitude = -r * r.log() if r < inv_e else abs(r * r.log()) + inv_e
    return acb(arb(0, magnitude.upper()))


# This internal function is an explicitly continuous real extension at zero.
_base_eval_expr = eval_expr


def eval_expr(expr, z, analytic, work):
    if expr.func.__name__ == "xlogabs":
        return xlogabs(eval_expr(expr.args[0], z, analytic, work), analytic)
    return _base_eval_expr(expr, z, analytic, work)


def _real_piece(expr, a, b, work):
    replacements = {}
    for node in sp.preorder_traversal(expr):
        if node.func == sp.Abs:
            try:
                pol = sp.Poly(node.args[0], X)
                if pol.degree() <= 1:
                    va = eval_expr(node.args[0], acb(a), False, work)
                    vb = eval_expr(node.args[0], acb(b), False, work)
                    if va.imag.is_zero() and vb.imag.is_zero():
                        if va.real >= 0 and vb.real >= 0:
                            replacements[node] = node.args[0]
                            continue
                        if va.real <= 0 and vb.real <= 0:
                            replacements[node] = -node.args[0]
                            continue
            except sp.PolynomialError:
                pass
            value = eval_expr(node.args[0], acb(ball(bounds(a)[0], bounds(b)[1])), False, work)
            if value.imag.is_zero() and value.real.lower() >= 0:
                replacements[node] = node.args[0]
            elif value.imag.is_zero() and value.real.upper() <= 0:
                replacements[node] = -node.args[0]
    return sp.cancel(expr.xreplace(replacements))


def _endpoint_transform(expr, a, b, work, notes):
    """Remove algebraic weights (alpha*x+beta)^p, or logarithmic weights."""
    expr = _real_piece(expr, a, b, work)
    for factor in sp.Mul.make_args(sp.factor(expr)):
        logarithm = factor.func == sp.log
        if logarithm:
            base, p = factor.args[0], None
        elif factor.is_Pow and factor.exp.is_Rational:
            base, p = factor.args
        else:
            continue
        try:
            poly = sp.Poly(base, X)
        except sp.PolynomialError:
            continue
        if poly.degree() != 1:
            continue
        alpha, beta = poly.nth(1), poly.nth(0)
        av = real_value(eval_expr(alpha, acb(0), False, work))
        bv = real_value(eval_expr(beta, acb(0), False, work))
        va, vb = av * a + bv, av * b + bv
        if not (va.is_zero() or vb.is_zero()):
            continue
        vmax = vb if va.is_zero() else va
        if not vmax > 0:
            continue
        rest = sp.cancel(expr / factor)
        c = -beta / alpha
        if not logarithm and p <= -1:
            gc = sp.simplify(rest.subs(X, c))
            if gc.is_finite is True and gc.is_zero is False:
                raise DomainError(
                    "divergent ordinary endpoint integral: nonzero coefficient times a power <= -1"
                )
            continue
        if logarithm:
            substitution = (X**2 - beta) / alpha
            transformed = 4 * sp.Function("xlogabs")(X) * rest.subs(X, substitution) / sp.Abs(alpha)
            end = vmax.sqrt()
            notes.append("logarithmic endpoint: alpha*x+beta=u^2; continuous u*log|u| enclosure")
        else:
            q, m = int(p.q), int(p.p)
            substitution = (X**q - beta) / alpha
            transformed = q * X ** (m + q - 1) * rest.subs(X, substitution) / sp.Abs(alpha)
            end = vmax.root(q)
            notes.append(f"algebraic endpoint: alpha*x+beta=u^{q}; power {p} removed exactly")
        return sp.cancel(transformed), arb(0), end
    return expr, a, b


def _singular_points(expr, a, b, work):
    try:
        singular = sp.singularities(expr, X)
    except (NotImplementedError, ValueError):
        return []
    if not isinstance(singular, sp.FiniteSet):
        return []
    out = []
    for point in singular:
        if point.is_real is not True or point.is_finite is not True:
            continue
        try:
            v = real_value(eval_expr(point, acb(0), False, work))
        except DomainError:
            continue
        if a < v and v < b:
            out.append((v, point))
    out.sort(key=lambda item: float(item[0].mid()))
    return out


def _finite(expr, a, b, work, notes, breaks=(), removables=()):
    if a > b:
        return -_finite(expr, b, a, work, notes, breaks, removables)
    if a.is_exact() and b.is_exact() and a == b:
        return acb(0)
    points = []
    for point in breaks:
        v = endpoint(point, work)
        if not a < v or not v < b:
            raise DomainError("every breakpoint must lie strictly inside the interval")
        points.append((v, parse(point)))
    known = {sp.simplify(p) for _, p in points}
    for pair in _singular_points(expr, a, b, work):
        if pair[1] not in known and pair[1] not in removables:
            points.append(pair)
    points.sort(key=lambda item: float(item[0].mid()))
    if points:
        total = acb(0)
        left = a
        for right, _ in points + [(b, None)]:
            if not left < right:
                raise DomainError("breakpoints overlap or are repeated")
            total += _finite(expr, left, right, work, notes, removables=removables)
            left = right
        return total
    expr, a, b = _endpoint_transform(expr, a, b, work, notes)
    evaluator = Evaluator(expr, work, removables)
    for v in (a, (a + b) / 2, b):
        trial = evaluator(acb(v), False)
        real_value(trial, "integrand at endpoint or midpoint")
    return work.quad(evaluator, acb(a), acb(b))


def _exp_tail(expr, a, work, notes):
    """Certified tail for P(x)*exp(-Q(x)); Q grows and is convex after R."""
    factors = sp.Mul.make_args(expr)
    exponent = sp.Integer(0)
    others = []
    found = False
    for f in factors:
        if f.func == sp.exp:
            exponent += f.args[0]
            found = True
        elif f.is_Pow and f.base.func == sp.exp and X not in f.exp.free_symbols:
            exponent += f.exp * f.base.args[0]
            found = True
        else:
            others.append(f)
    if not found:
        return None
    try:
        q = sp.Poly(-exponent, X)
        p = sp.Poly(sp.Mul(*others), X)
    except sp.PolynomialError:
        return None
    if q.degree() < 1:
        return None
    r = 1
    while not aq(r) > a:
        r *= 2
    threshold = arb((1, -ctx.prec + 24))
    for _ in range(max(64, ctx.prec)):
        derivs = [
            real_value(eval_expr(sp.diff(q.as_expr(), X, k).subs(X, r), acb(0), False, work))
            for k in range(1, q.degree() + 1)
        ]
        if derivs[0] > 0 and all(d >= 0 for d in derivs[1:]):
            slope = derivs[0]
            coefficient = arb(0)
            for k in range(p.degree() + 1):
                val = real_value(
                    eval_expr(sp.diff(p.as_expr(), X, k).subs(X, r), acb(0), False, work)
                )
                coefficient += abs(val) / slope ** (k + 1)
            qval = real_value(eval_expr(q.as_expr().subs(X, r), acb(0), False, work))
            tail = (-qval).exp() * coefficient
            if tail.upper() < threshold:
                finite = _finite(expr, a, aq(r), work, notes)
                notes.append(
                    f"infinite tail bounded by convex-polynomial exponential tangent at R={r}"
                )
                notes.append("tail absolute upper bound " + tail.upper().str(12, radius=False))
                return finite + acb(arb(0, tail.upper()))
        r *= 2
    return None


def _infinite(expr, a, b, work, notes):
    if a == sp.oo or b == -sp.oo:
        return -_infinite(expr, b, a, work, notes)
    if a == -sp.oo and b == sp.oo:
        notes.append("whole real line split into two independently convergent halves")
        return _infinite(expr.subs(X, -X), arb(0), sp.oo, work, notes) + _infinite(
            expr, arb(0), sp.oo, work, notes
        )
    if a == -sp.oo:
        return _infinite(expr.subs(X, -X), -b, sp.oo, work, notes)
    if b != sp.oo:
        return _finite(expr, a, b, work, notes)
    tail = _exp_tail(expr, a, work, notes)
    if tail is not None:
        return tail
    # Compactification is generic; rational cancellation removes apparent endpoint poles.
    aa = parse(ratstr(exact(a.mid())))
    if not a.is_exact():
        raise CertificationError(
            "infinite compactification currently requires an exact finite bound"
        )
    transformed = sp.cancel(expr.subs(X, aa + X / (1 - X)) / (1 - X) ** 2)
    notes.append("infinite compactification x=a+u/(1-u), with exact symbolic rational cancellation")
    return _finite(transformed, arb(0), arb(1), work, notes)


def _principal_value(expr, a, b, poles, work, notes):
    if a in (sp.oo, -sp.oo) or b in (sp.oo, -sp.oo):
        raise DomainError(
            "finite local PV neighborhoods required; use pv_infinity for a symmetric whole-line PV"
        )
    if a > b:
        return -_principal_value(expr, b, a, poles, work, notes)
    if (
        expr == 1 / sp.log(X)
        and a.is_zero()
        and b > 1
        and [parse(p) for p in poles] == [sp.Integer(1)]
    ):
        notes.append(
            "logarithmic PV regularization: gamma+log(log(b))+integral_0^log(b) exprel(t) dt; same shared quadrature backend"
        )
        return eval_expr(sp.li(X), acb(b), False, work)
    regular = expr
    correction = acb(0)
    cs = []
    for item in poles:
        c = parse(item)
        cv = endpoint(item, work)
        if not a < cv or not cv < b:
            raise DomainError("PV pole must be strictly inside the interval")
        if c in cs:
            raise DomainError("duplicate PV pole")
        try:
            expansion = sp.series(expr.subs(X, c + T), T, 0, 1).removeO().expand()
        except (ValueError, NotImplementedError) as exc:
            raise DomainError("cannot certify a Laurent principal part at this PV point") from exc
        principal = sp.Integer(0)
        for term in sp.Add.make_args(expansion):
            coefficient, power = term.as_coeff_exponent(T)
            if power.is_Integer is not True or T in coefficient.free_symbols:
                raise DomainError("PV requires a certified meromorphic Laurent principal part")
            if power >= 0:
                continue
            k = -int(power)
            if k % 2 == 0 and coefficient != 0:
                raise DomainError(
                    "Cauchy PV diverges: a nonzero even-order Laurent pole remains (Hadamard finite parts are not substituted)"
                )
            principal += coefficient / (X - c) ** k
            rv = eval_expr(coefficient, acb(0), False, work)
            if k == 1:
                correction += rv * acb((b - cv) / (cv - a)).log()
            else:
                correction += rv * ((acb(b - cv) ** (1 - k)) - (acb(a - cv) ** (1 - k))) / (1 - k)
        remainder = sp.cancel(expr - principal)
        limit = sp.limit(remainder, X, c)
        if limit.has(sp.oo, -sp.oo, sp.zoo, sp.nan) or limit.is_finite is not True:
            raise DomainError("cannot certify the remaining singularity is removable")
        regular -= principal
        cs.append(c)
    regular = sp.cancel(regular)
    notes.append(
        "generic Cauchy PV: Laurent principal parts subtracted; odd-order poles integrated exactly; analytic remainder uses shared quadrature"
    )
    return _finite(regular, a, b, work, notes, removables=cs) + correction


def _pv_infinity(expr, a, b, poles, work, notes):
    if not (a == -sp.oo and b == sp.oo):
        raise DomainError("pv_infinity requires a=-inf and b=inf")
    radius = 1
    for point in poles:
        c = endpoint(point, work)
        while not aq(radius) > abs(c):
            radius *= 2
    core = (
        _principal_value(expr, aq(-radius), aq(radius), poles, work, notes)
        if poles
        else _finite(expr, aq(-radius), aq(radius), work, notes)
    )
    paired = sp.cancel(expr + expr.subs(X, -X))
    notes.append(
        "explicit symmetric PV at infinity: finite central interval plus integral_R^infinity (f(t)+f(-t)) dt"
    )
    return core + _infinite(paired, aq(radius), sp.oo, work, notes)


def integrate(
    expr,
    a,
    b,
    digits=100,
    *,
    breaks=(),
    pv=(),
    pv_infinity=False,
    eval_limit=100000,
    max_attempts=8,
):
    if not isinstance(digits, int) or digits < 1:
        raise DomainError("digits must be a positive integer")
    domain_guard = DomainGuard(parse(expr, preserve=True))
    expression = stable_expr(parse(expr))
    initial = math.ceil(digits * math.log2(10)) + 64
    attempts = []
    started = time.perf_counter()
    for attempt in range(max_attempts):
        bits = initial * (2**attempt)
        with ctx.workprec(bits):
            work = Work(eval_limit)
            notes = []
            av, bv = endpoint(a, work), endpoint(b, work)
            domain_guard.validate(a, b, work)
            if parse(a) == parse(b):
                result = acb(0)
            elif pv_infinity:
                result = _pv_infinity(expression, av, bv, pv, work, notes)
            elif pv:
                result = _principal_value(expression, av, bv, pv, work, notes)
            elif av in (sp.oo, -sp.oo) or bv in (sp.oo, -sp.oo):
                result = _infinite(expression, av, bv, work, notes)
            else:
                result = _finite(expression, av, bv, work, notes, breaks)
            real = real_value(result, "integral enclosure")
            attempts.append(
                {
                    "bits": bits,
                    "quadrature_calls": work.calls,
                    "integrand_evaluations": work.evaluations,
                    "ball": real.str(20),
                }
            )
            cert = certificate(
                real,
                digits,
                extra={
                    "expression": str(expression),
                    "a": str(a),
                    "b": str(b),
                    "pv": [str(p) for p in pv],
                    "pv_infinity": pv_infinity,
                    "li_regularizations": work.li_regularizations,
                    "methods": notes,
                    "original_real_domain_checked_ae": True,
                    "domain_obligations": [str(c) for c in domain_guard.conditions],
                    "attempts": attempts,
                    "quadrature_calls": sum(t["quadrature_calls"] for t in attempts),
                    "integrand_evaluations": sum(t["integrand_evaluations"] for t in attempts),
                    "seconds": time.perf_counter() - started,
                },
            )
            if cert:
                return cert
    raise CertificationError(
        "valid enclosure did not reach requested accuracy within the configurable precision/work budget"
    )


class IntegralFunction:
    """F(x)=integral_a^x expr(t)dt - target, sharing the same certified backend."""

    def __init__(self, expr, a=0, target=0, digits=100):
        self.domain_expr = parse(expr, preserve=True)
        self.domain_guard = DomainGuard(self.domain_expr)
        self.expr = parse(expr)
        self.a = parse(a, preserve=True)
        self.target = parse(target, preserve=True)
        self.digits = digits
        if X in self.target.free_symbols:
            raise DomainError("IntegralFunction target must be a constant")
        validate_constant_domain(self.target)

    def __call__(self, x, digits=None):
        requested = digits or self.digits
        for attempt in range(8):
            guard = 0 if attempt == 0 else 32 * 2 ** (attempt - 1)
            result = integrate(self.domain_expr, self.a, x, requested + guard)
            with ctx.workprec(result.report["working_precision_bits"]):
                work = Work()
                value = result.value - real_value(eval_expr(self.target, acb(0), False, work))
                provenance = {
                    k: result.report[k]
                    for k in (
                        "expression",
                        "a",
                        "b",
                        "methods",
                        "original_real_domain_checked_ae",
                        "domain_obligations",
                        "attempts",
                        "quadrature_calls",
                        "integrand_evaluations",
                    )
                }
                provenance.update(
                    target=str(self.target), subtraction_precision_attempts=attempt + 1
                )
                cert = certificate(value, requested, "integral_defined_function", provenance)
                if cert:
                    return cert
        raise CertificationError(
            "target subtraction did not certify within the configurable precision budget"
        )

    def domain(self, z, work):
        start = endpoint(self.a, work)
        lower = min(bounds(start)[0], bounds(z.real)[0])
        upper = max(bounds(start)[1], bounds(z.real)[1])
        self.domain_guard.validate(parse(ratstr(lower)), parse(ratstr(upper)), work)
        validate_constant_domain(self.target)

    def evaluate(self, z, work):
        self.domain(z, work)
        start = endpoint(self.a, work)
        if z.imag.is_zero():
            value = _finite(self.expr, start, z.real, work, [])
        else:
            value = work.quad(Evaluator(self.expr, work), acb(start), z)
        return value - eval_expr(self.target, acb(0), False, work)

    def derivative(self, z, work):
        return eval_expr(self.expr, z, True, work)


class ScalarFunction:
    def __init__(self, expr):
        self.domain_expr = parse(expr, preserve=True)
        self.expr = stable_expr(parse(expr))
        self.deriv = sp.diff(self.expr, X)
        # SymPy knows li'(x), while its evaluation below still uses our quadrature.

    def evaluate(self, z, work):
        return eval_expr(self.expr, z, True, work)

    def domain(self, z, work):
        work.domain_check = True
        try:
            return eval_expr(self.domain_expr, z, True, work)
        finally:
            work.domain_check = False

    def derivative(self, z, work):
        return eval_expr(self.deriv, z, True, work)


def _sign(v):
    r = real_value(v, "root function value")
    if r > 0:
        return 1
    if r < 0:
        return -1
    if r.is_zero():
        return 0
    return None


def root(expr, lo, hi, digits=100, *, integral_a=None, target=0, eval_limit=100000, max_attempts=8):
    if digits < 1:
        raise DomainError("digits must be positive")
    function = (
        expr
        if isinstance(expr, IntegralFunction)
        else (
            IntegralFunction(expr, integral_a, target, digits)
            if integral_a is not None
            else ScalarFunction(expr)
        )
    )
    initial = math.ceil(digits * math.log2(10)) + 96
    attempts = []
    started = time.perf_counter()
    domain_failure = None
    for attempt in range(max_attempts):
        with ctx.workprec(initial * 2**attempt):
            work = Work(eval_limit)
            al, bu = endpoint(lo, work), endpoint(hi, work)
            if not al < bu:
                if al > bu or (al.is_exact() and bu.is_exact() and al == bu):
                    raise DomainError("root bracket requires lo < hi")
                continue
            left, right = bounds(al)[0], bounds(bu)[1]
            if left >= right:
                raise DomainError("root bracket requires lo < hi")
            entire = acb(ball(left, right))
            if isinstance(function, ScalarFunction):
                original = function.domain(entire, work)
                if not original.is_finite() or not original.imag.is_zero():
                    domain_failure = "original input expression is not certified real and analytic on the whole bracket; a pole, jump, or raw undefined quotient may be present"
                    continue
            if isinstance(function, IntegralFunction):
                function.domain(entire, work)
            continuous = function.derivative(entire, work)
            if not continuous.is_finite() or not continuous.imag.is_zero():
                domain_failure = "cannot certify continuity on the whole bracket; it may cross a pole or branch boundary"
                continue
            d0 = continuous.real
            unique = bool(d0 > 0 or d0 < 0)
            # First certify signs on the ORIGINAL endpoint balls. Widening an
            # uncertain endpoint must never admit a root outside the user's range.
            original_fl = function.evaluate(acb(al), work)
            original_fr = function.evaluate(acb(bu), work)
            original_sl, original_sr = _sign(original_fl), _sign(original_fr)
            if original_sl is None or original_sr is None:
                continue
            if original_sl == 0 or original_sr == 0:
                endpoint_ball = al if original_sl == 0 else bu
                cert = certificate(
                    endpoint_ball,
                    digits,
                    "root",
                    {"unique_on_initial_bracket": unique, "endpoint_root": True},
                )
                if cert:
                    return cert
                continue
            if original_sl == original_sr:
                raise DomainError("endpoint signs do not bracket a root")
            fl, fr = function.evaluate(acb(aq(left)), work), function.evaluate(acb(aq(right)), work)
            sl, sr = _sign(fl), _sign(fr)
            if sl != original_sl or sr != original_sr:
                continue
            iterations = 0
            newton_steps = 0
            for iterations in range(1, max(256, 4 * initial) + 1):
                enclosing = ball(left, right)
                cert = certificate(enclosing, digits, "root")
                if cert:
                    cert.report.update(
                        {
                            "expression": str(function.expr),
                            "initial_bracket": [str(lo), str(hi)],
                            "left_sign": sl,
                            "right_sign": sr,
                            "sign_check_left_exact": ratstr(left),
                            "sign_check_right_exact": ratstr(right),
                            "left_function_enclosure": fl.real.str(digits + 12),
                            "right_function_enclosure": fr.real.str(digits + 12),
                            "unique_on_initial_bracket": unique,
                            "derivative_initial_enclosure": d0.str(25),
                            "iterations": iterations - 1,
                            "interval_newton_steps": newton_steps,
                            "quadrature_calls": work.calls,
                            "integrand_evaluations": work.evaluations,
                            "li_regularizations": work.li_regularizations,
                            "method": "original-expression domain guard; original-endpoint-ball signs; whole-bracket derivative; interval Newton with bisection fallback",
                            "original_expression_domain_checked": True,
                            "original_endpoint_signs": [original_sl, original_sr],
                            "seconds": time.perf_counter() - started,
                            "attempts": attempts
                            + [{"bits": ctx.prec, "iterations": iterations - 1}],
                        }
                    )
                    if isinstance(function, IntegralFunction):
                        cert.report.update(
                            integral_lower=str(function.a), target=str(function.target)
                        )
                    return cert
                mid = (left + right) / 2
                fm = function.evaluate(acb(aq(mid)), work)
                sm = _sign(fm)
                if sm == 0:
                    cert = certificate(
                        aq(mid),
                        digits,
                        "root",
                        {
                            "unique_on_initial_bracket": unique,
                            "exact_zero": True,
                            "quadrature_calls": work.calls,
                        },
                    )
                    if cert:
                        return cert
                derivative = function.derivative(acb(enclosing), work)
                accepted = False
                if (
                    derivative.is_finite()
                    and derivative.imag.is_zero()
                    and (derivative.real > 0 or derivative.real < 0)
                ):
                    image = aq(mid) - fm.real / derivative.real
                    il, iu = bounds(image)
                    il, iu = max(left, il), min(right, iu)
                    if il < iu and iu - il < (right - left) * Fraction(3, 4):
                        pad = max((iu - il) / 8, Fraction(1, 1 << max(8, ctx.prec - 24)))
                        nl, nr = max(left, il - pad), min(right, iu + pad)
                        nfl, nfr = function.evaluate(acb(aq(nl)), work), function.evaluate(
                            acb(aq(nr)), work
                        )
                        nsl, nsr = _sign(nfl), _sign(nfr)
                        if nsl == sl and nsr == sr:
                            left, right, fl, fr = nl, nr, nfl, nfr
                            newton_steps += 1
                            accepted = True
                if not accepted:
                    if sm is not None:
                        if sm == sl:
                            left, fl = mid, fm
                        else:
                            right, fr = mid, fm
                    else:
                        # A symbolic endpoint (e.g. pi) can make the midpoint
                        # enclosure straddle an exact root at every precision.
                        # Certified quarter-point signs still contract the bracket.
                        ql, qr = (3 * left + right) / 4, (left + 3 * right) / 4
                        fql, fqr = function.evaluate(acb(aq(ql)), work), function.evaluate(
                            acb(aq(qr)), work
                        )
                        sql, sqr = _sign(fql), _sign(fqr)
                        choices = [(left, fl, sl), (ql, fql, sql), (qr, fqr, sqr), (right, fr, sr)]
                        for p0, p1 in zip(choices, choices[1:]):
                            if p0[2] in (-1, 1) and p1[2] in (-1, 1) and p0[2] != p1[2]:
                                left, fl, sl = p0
                                right, fr, sr = p1
                                accepted = True
                                break
                        if not accepted:
                            break
            attempts.append(
                {"bits": ctx.prec, "iterations": iterations, "quadrature_calls": work.calls}
            )
    if domain_failure:
        raise DomainError(domain_failure)
    raise CertificationError(
        "root enclosure did not attain requested accuracy within the configurable work budget"
    )


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="operation", required=True)
    integ = subs.add_parser("integrate")
    rt = subs.add_parser("root")
    for p in (integ, rt):
        p.add_argument("--expr", required=True)
        p.add_argument("--digits", type=int, default=100)
        p.add_argument("--json")
        p.add_argument("--eval-limit", type=int, default=100000)
        p.add_argument("--max-attempts", type=int, default=8)
    integ.add_argument("--a", required=True)
    integ.add_argument("--b", required=True)
    integ.add_argument("--breaks", default="")
    integ.add_argument("--pv", default="")
    integ.add_argument("--pv-infinity", action="store_true")
    rt.add_argument("--lo", required=True)
    rt.add_argument("--hi", required=True)
    rt.add_argument("--integral-a")
    rt.add_argument("--target", default="0")
    args = parser.parse_args(argv)
    try:
        common = {
            "digits": args.digits,
            "eval_limit": args.eval_limit,
            "max_attempts": args.max_attempts,
        }
        if args.operation == "integrate":
            res = integrate(
                args.expr,
                args.a,
                args.b,
                breaks=[x for x in args.breaks.split(",") if x],
                pv=[x for x in args.pv.split(",") if x],
                pv_infinity=args.pv_infinity,
                **common,
            )
        else:
            res = root(
                args.expr,
                args.lo,
                args.hi,
                integral_a=args.integral_a,
                target=args.target,
                **common,
            )
        report = res.report
        status = 0
    except (CalculusError, ValueError, NotImplementedError) as e:
        report = {"status": "not_certified", "error": str(e), "error_type": type(e).__name__}
        status = 2
    rendered = json.dumps(report, indent=2) + "\n"
    if args.json:
        Path(args.json).write_text(rendered)
    print(rendered, end="")
    return status


if __name__ == "__main__":
    raise SystemExit(main())
