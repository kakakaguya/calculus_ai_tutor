"""微分的解題步驟：遞迴拆解函數結構，記錄每一層用到的微分規則。

判斷順序：常數 → x 本身 → 加減 → 乘除（常數倍、商、乘積）→ 次方 → 已知函數 → 隱函數。
每一步的結果都由 sp.diff 計算，因此一定正確；這裡只負責「說明用了哪條規則」。
"""

import sympy as sp
from sympy.core.function import AppliedUndef

from mathcore.printing import to_latex
from mathcore.schema import SolutionStep
from mathcore.steps.common import make_step, placeholder_for

MAX_DEPTH = 25  # 遞迴深度上限，超過就不再細分

# 函數類別 → （規則代號, 中文名稱, 公式）
_FUNCTION_RULES: dict[type, tuple[str, str, str]] = {
    sp.sin: ("trig", "三角函數的導數", "(sin x)' = cos x"),
    sp.cos: ("trig", "三角函數的導數", "(cos x)' = −sin x"),
    sp.tan: ("trig", "三角函數的導數", "(tan x)' = sec²x"),
    sp.cot: ("trig", "三角函數的導數", "(cot x)' = −csc²x"),
    sp.sec: ("trig", "三角函數的導數", "(sec x)' = sec x·tan x"),
    sp.csc: ("trig", "三角函數的導數", "(csc x)' = −csc x·cot x"),
    sp.asin: ("inverse_trig", "反三角函數的導數", "(arcsin x)' = 1/√(1−x²)"),
    sp.acos: ("inverse_trig", "反三角函數的導數", "(arccos x)' = −1/√(1−x²)"),
    sp.atan: ("inverse_trig", "反三角函數的導數", "(arctan x)' = 1/(1+x²)"),
    sp.acot: ("inverse_trig", "反三角函數的導數", "(arccot x)' = −1/(1+x²)"),
    sp.asec: ("inverse_trig", "反三角函數的導數", "(arcsec x)' = 1/(|x|·√(x²−1))"),
    sp.acsc: ("inverse_trig", "反三角函數的導數", "(arccsc x)' = −1/(|x|·√(x²−1))"),
    sp.sinh: ("hyperbolic", "雙曲函數的導數", "(sinh x)' = cosh x"),
    sp.cosh: ("hyperbolic", "雙曲函數的導數", "(cosh x)' = sinh x"),
    sp.tanh: ("hyperbolic", "雙曲函數的導數", "(tanh x)' = sech²x"),
    sp.exp: ("exponential", "指數函數的導數", "(eˣ)' = eˣ"),
    sp.log: ("log_rule", "對數函數的導數", "(ln x)' = 1/x"),
    sp.Abs: ("abs_rule", "絕對值的導數", "(|x|)' = x/|x|（x ≠ 0）"),
}


def _result(f: sp.Expr, x: sp.Symbol) -> sp.Expr:
    return sp.diff(f, x)


def _chain(f: sp.Expr, x: sp.Symbol, outer: sp.Expr, inner: sp.Expr, u: sp.Symbol, depth: int) -> SolutionStep:
    """連鎖律：先對外層（以 u 表示）微分，再乘上內層的導數。"""
    return make_step(
        "chain_rule",
        "連鎖律（合成函數）",
        "[f(g(x))]' = f'(g(x))·g'(x)",
        f,
        _result(f, x),
        {"outer": outer, "inner": inner, "variable": x},
        (_step(outer, u, depth + 1), _step(inner, x, depth + 1)),
    )


def _mul(f: sp.Mul, x: sp.Symbol, depth: int) -> SolutionStep:
    """乘法：先抽出常數倍；分母含 x 時用商法則；否則用乘積法則（多個因式時拆成第一個 × 其餘）。"""
    constant, rest = f.as_independent(x, as_Add=False)
    if constant != 1:
        return make_step(
            "constant_multiple", "常數倍法則", "[c·f(x)]' = c·f'(x)", f, _result(f, x),
            {"c": constant, "variable": x}, (_step(rest, x, depth + 1),),
        )
    numerator, denominator = sp.fraction(f, exact=True)
    if denominator != 1 and denominator.has(x) and numerator.has(x):
        return make_step(
            "quotient_rule", "商法則", "(u/v)' = (u'v − uv')/v²", f, _result(f, x),
            {"u": numerator, "v": denominator, "variable": x},
            (_step(numerator, x, depth + 1), _step(denominator, x, depth + 1)),
        )
    first, others = f.args[0], sp.Mul(*f.args[1:])
    return make_step(
        "product_rule", "乘積法則", "(uv)' = u'v + uv'", f, _result(f, x),
        {"u": first, "v": others, "variable": x},
        (_step(first, x, depth + 1), _step(others, x, depth + 1)),
    )


def _pow(f: sp.Pow, x: sp.Symbol, depth: int) -> SolutionStep:
    """次方：底數含 x 且指數為常數 → 冪次法則（必要時加連鎖律）；
    指數含 x 且底數為常數 → 指數函數；兩者都含 x → 對數微分法。"""
    base, exponent = f.base, f.exp
    u = placeholder_for(f)
    if not exponent.has(x):
        if base == x:
            return make_step("power_rule", "冪次法則", "(xⁿ)' = n·xⁿ⁻¹", f, _result(f, x), {"n": exponent, "variable": x})
        return _chain(f, x, u**exponent, base, u, depth)
    if not base.has(x):
        if exponent == x:
            return make_step("exponential_base", "指數函數的導數", "(aˣ)' = aˣ·ln a", f, _result(f, x), {"a": base, "variable": x})
        return _chain(f, x, base**u, exponent, u, depth)
    logarithm = exponent * sp.log(base)
    return make_step(
        "logarithmic_differentiation", "對數微分法", "y = u^v ⇒ ln y = v·ln u ⇒ y'/y = (v·ln u)'",
        f, _result(f, x), {"ln y": logarithm, "variable": x}, (_step(logarithm, x, depth + 1),),
    )


def _function(f: sp.Function, x: sp.Symbol, depth: int) -> SolutionStep:
    """已知函數（三角、指數、對數…）：參數就是 x 時直接套公式，否則用連鎖律。"""
    rule, title, formula = _FUNCTION_RULES[type(f)]
    argument = f.args[0]
    if argument == x:
        return make_step(rule, title, formula, f, _result(f, x), {"variable": x})
    u = placeholder_for(f)
    return _chain(f, x, f.func(u), argument, u, depth)


def _undefined(f: AppliedUndef, x: sp.Symbol, depth: int) -> SolutionStep:
    """未知函數（例如隱函數 y(x)）：導數記為 y'，參數不是 x 時再套連鎖律。"""
    if f.args == (x,):
        name = f.func.__name__
        return make_step(
            "implicit_function", f"隱函數（{name} 是 {x} 的函數）", f"d/d{x} {name}({x}) = {name}'",
            f, _result(f, x), {"variable": x},
        )
    u = placeholder_for(f)
    return _chain(f, x, f.func(u), f.args[0], u, depth)


def _integral(f: sp.Integral, x: sp.Symbol, depth: int) -> SolutionStep:
    """上下限含 x 的積分：微積分基本定理（第一部分）＋連鎖律。被積函數也含 x 時只標示求導。"""
    (t, lower, upper), = f.limits
    parts = {"integrand": f.function, "dummy": t, "lower": lower, "upper": upper, "variable": x,
             "how": _fundamental_theorem_how(f.function, t, lower, upper, x)}
    bounds = [_step(bound, x, depth + 1) for bound in (upper, lower) if bound.has(x)]
    return make_step(
        "fundamental_theorem_part1", "微積分基本定理（第一部分）",
        "[從 h(x) 積到 g(x) 的 ∫ f(t) dt]' = f(g(x))·g'(x) − f(h(x))·h'(x)", f, _result(f, x), parts, bounds,
    )


def _fundamental_theorem_how(integrand: sp.Expr, t: sp.Symbol, lower: sp.Expr, upper: sp.Expr, x: sp.Symbol) -> str:
    """依 x 出現在上限、下限或兩者，說明微積分基本定理怎麼用（給「為什麼」按鈕）。"""
    f, a, b, dummy = to_latex(integrand), to_latex(lower), to_latex(upper), to_latex(t)
    if not lower.has(x):
        return f"把上限 \\({b}\\) 代入被積函數 \\({f}\\) 中的 \\({dummy}\\)，再依連鎖律乘上上限的導數。"
    if not upper.has(x):
        return (
            f"{x} 在下限，先交換上下限並加上負號：\\(\\int_{{{a}}}^{{{b}}} = -\\int_{{{b}}}^{{{a}}}\\)，"
            f"所以把下限 \\({a}\\) 代入被積函數 \\({f}\\)，乘上下限的導數，最後加上負號。"
        )
    return (
        f"上限的項是「把上限 \\({b}\\) 代入 \\({f}\\)，乘上上限的導數」，"
        f"再減去下限 \\({a}\\) 對應的同樣一項。"
    )


def _is_variable_limit_integral(f: sp.Expr, x: sp.Symbol) -> bool:
    return isinstance(f, sp.Integral) and len(f.limits) == 1 and len(f.limits[0]) == 3 and not f.function.has(x)


def _step(f: sp.Expr, x: sp.Symbol, depth: int) -> SolutionStep:
    """依函數結構選擇微分規則（遞迴）。"""
    if depth > MAX_DEPTH:
        return make_step("derivative", "求導", "", f, _result(f, x), {"variable": x})
    if not f.has(x):
        return make_step("constant", "常數的導數", "(c)' = 0", f, sp.Integer(0), {"variable": x})
    if f == x:
        return make_step("identity", "變數本身的導數", "(x)' = 1", f, sp.Integer(1), {"variable": x})
    if isinstance(f, sp.Add):
        return make_step(
            "sum_rule", "加法法則（逐項微分）", "(f ± g)' = f' ± g'", f, _result(f, x),
            {"variable": x}, [_step(term, x, depth + 1) for term in f.args],
        )
    if isinstance(f, sp.Mul):
        return _mul(f, x, depth)
    if isinstance(f, sp.Pow):
        return _pow(f, x, depth)
    if isinstance(f, AppliedUndef):
        return _undefined(f, x, depth)
    if _is_variable_limit_integral(f, x):
        return _integral(f, x, depth)
    if type(f) in _FUNCTION_RULES and len(f.args) == 1:
        return _function(f, x, depth)
    return make_step("derivative", "求導", "", f, _result(f, x), {"variable": x})


def prefer_simpler(expr: sp.Expr) -> sp.Expr:
    """高階導數每一階之間先化簡，讓下一階的步驟比較短。"""
    simplified = sp.simplify(expr)
    return simplified if sp.count_ops(simplified) <= sp.count_ops(expr) else expr


def derivative_steps(f: sp.Expr, x: sp.Symbol, order: int = 1) -> tuple[SolutionStep, ...]:
    """產生 f 對 x 微分 order 次的解題步驟。

    一階：回傳一個步驟樹。
    高階：每一階一個「第 k 階導數」步驟，底下是該階的步驟樹；每階之間會先化簡。
    """
    if order == 1:
        return (_step(f, x, 0),)
    steps = []
    current = f
    for k in range(1, order + 1):
        tree = _step(current, x, 0)
        following = prefer_simpler(sp.diff(current, x))
        steps.append(make_step("nth_derivative", f"第 {k} 階導數", "", current, following, {"variable": x}, (tree,)))
        current = following
    return tuple(steps)
