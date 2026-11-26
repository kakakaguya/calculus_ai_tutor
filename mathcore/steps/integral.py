"""積分的解題步驟：把 SymPy 的 integral_steps（manualintegrate 的規則樹）轉成統一的步驟格式。

integral_steps 模仿人工解題的方式（代換、分部積分、部分分式…），
因此它的結果形式可能和 sp.integrate 不同（相差常數或寫法），由 Engine 負責檢查兩者一致。
"""

import dataclasses

import sympy as sp
from sympy.integrals import manualintegrate as mi
from sympy.functions.elementary.trigonometric import TrigonometricFunction

from mathcore.parsing import make_symbol
from mathcore.schema import SolutionStep
from mathcore.steps.common import make_step

# manualintegrate 規則類別名稱 → （規則代號, 中文名稱, 公式）
_RULES: dict[str, tuple[str, str, str]] = {
    "ConstantRule": ("constant", "常數的積分", "∫c dx = c·x + C"),
    "ConstantTimesRule": ("constant_multiple", "常數倍", "∫c·f(x) dx = c·∫f(x) dx"),
    "PowerRule": ("power_rule", "冪次法則", "∫xⁿ dx = xⁿ⁺¹/(n+1) + C（n ≠ −1）"),
    "NestedPowRule": ("power_rule", "冪次法則", "∫xⁿ dx = xⁿ⁺¹/(n+1) + C（n ≠ −1）"),
    "AddRule": ("sum_rule", "加法法則（逐項積分）", "∫(f ± g) dx = ∫f dx ± ∫g dx"),
    "URule": ("u_substitution", "變數代換", "令 u = g(x)，則 du = g'(x) dx"),
    "PartsRule": ("integration_by_parts", "分部積分", "∫u dv = uv − ∫v du"),
    "CyclicPartsRule": ("cyclic_integration_by_parts", "循環分部積分", "分部積分兩次後出現原積分，移項求解"),
    "ExpRule": ("exponential", "指數函數的積分", "∫eˣ dx = eˣ + C；∫aˣ dx = aˣ/ln a + C"),
    "ReciprocalRule": ("reciprocal", "倒數的積分", "∫1/x dx = ln|x| + C"),
    "SinRule": ("trig", "三角函數的積分", "∫sin x dx = −cos x + C"),
    "CosRule": ("trig", "三角函數的積分", "∫cos x dx = sin x + C"),
    "Sec2Rule": ("trig", "三角函數的積分", "∫sec²x dx = tan x + C"),
    "Csc2Rule": ("trig", "三角函數的積分", "∫csc²x dx = −cot x + C"),
    "SecTanRule": ("trig", "三角函數的積分", "∫sec x·tan x dx = sec x + C"),
    "CscCotRule": ("trig", "三角函數的積分", "∫csc x·cot x dx = −csc x + C"),
    "ArctanRule": ("inverse_trig", "反三角函數形式", "∫1/(a² + x²) dx = (1/a)·arctan(x/a) + C"),
    "ArcsinRule": ("inverse_trig", "反三角函數形式", "∫1/√(1 − x²) dx = arcsin x + C"),
    "ArcsinhRule": ("inverse_hyperbolic", "反雙曲函數形式", "∫1/√(1 + x²) dx = arcsinh x + C"),
    "TrigSubstitutionRule": ("trig_substitution", "三角代換", "依根號形式令 x = a·sin θ、a·tan θ 或 a·sec θ"),
    "SqrtQuadraticRule": ("sqrt_quadratic", "根號內二次式的積分", ""),
    "ReciprocalSqrtQuadraticRule": ("sqrt_quadratic", "根號內二次式的積分", ""),
    "SqrtQuadraticDenomRule": ("sqrt_quadratic", "根號內二次式的積分", ""),
    "CompleteSquareRule": ("complete_square", "配方", "把二次式配成 (x + p)² + q"),
    "PiecewiseRule": ("piecewise", "分段積分", "依參數範圍分段計算"),
    "HyperbolicRule": ("hyperbolic", "雙曲函數的積分", ""),
    "SinhRule": ("hyperbolic", "雙曲函數的積分", "∫sinh x dx = cosh x + C"),
    "CoshRule": ("hyperbolic", "雙曲函數的積分", "∫cosh x dx = sinh x + C"),
    "DerivativeRule": ("derivative", "導數的積分", "∫f'(x) dx = f(x) + C"),
}
_SPECIAL = {
    "ErfRule", "FresnelSRule", "FresnelCRule", "SiRule", "CiRule", "EiRule", "LiRule",
    "ShiRule", "ChiRule", "UpperGammaRule", "EllipticERule", "EllipticFRule", "PolylogRule",
}


def _describe(rule: mi.Rule) -> tuple[str, str, str]:
    """取得規則的代號、中文名稱與公式。改寫規則依情況分成部分分式或三角恆等式。"""
    name = type(rule).__name__
    if name == "RewriteRule":
        if rule.integrand.is_rational_function(rule.variable):
            return "partial_fractions", "部分分式分解", "把有理函數拆成幾個簡單分式的和，再逐項積分"
        if rule.integrand.has(TrigonometricFunction):
            return "rewrite", "用三角恆等式改寫", "例如 sin²x = (1 − cos 2x)/2"
        return "rewrite", "改寫被積函數", ""
    if name in _SPECIAL:
        return "special_function", "特殊函數", "結果以非初等函數表示"
    return _RULES.get(name, ("integral", "積分", ""))


def _children(rule: mi.Rule) -> list[mi.Rule]:
    """取出子規則（欄位本身是規則，或是規則的列表）。"""
    found: list[mi.Rule] = []
    for field in dataclasses.fields(rule):
        value = getattr(rule, field.name)
        if isinstance(value, mi.Rule):
            found.append(value)
        elif isinstance(value, (list, tuple)):
            found.extend(item for item in value if isinstance(item, mi.Rule))
    return found


def _has_unknown(rule: mi.Rule) -> bool:
    """規則樹中只要有一處 SymPy 不會積（DontKnowRule），就不提供步驟。"""
    if isinstance(rule, mi.DontKnowRule):
        return True
    return any(_has_unknown(child) for child in _children(rule))


def _readable(expr: sp.Basic) -> sp.Basic:
    """把代換用的內部變數（印出來是 _u）換成一般變數 u。"""
    return expr.xreplace({d: make_symbol(d.name) for d in expr.atoms(sp.Dummy)})


def _parts(rule: mi.Rule) -> dict[str, sp.Basic]:
    """規則中的各部分（例如分部積分的 u、dv）。變數代換只保留 u = g(x)。"""
    if isinstance(rule, mi.URule):
        return {"u": _readable(rule.u_func)}
    skip = {"integrand", "variable"}
    return {
        field.name: _readable(getattr(rule, field.name))
        for field in dataclasses.fields(rule)
        if field.name not in skip and isinstance(getattr(rule, field.name), sp.Basic)
    }


def _convert(rule: mi.Rule) -> SolutionStep:
    """把一個 manualintegrate 規則（遞迴）轉成 SolutionStep。多種解法時只取第一種。"""
    if isinstance(rule, mi.AlternativeRule):
        return _convert(rule.alternatives[0])
    code, title, formula = _describe(rule)
    # 循環分部積分內層的 PartsRule 沒有 integrand（也不能單獨計算），改用 u·dv 表示、結果留空
    is_partial = rule.integrand is None
    integrand = rule.u * rule.dv if is_partial else rule.integrand
    result = None if is_partial else _readable(rule.eval())
    return make_step(
        code, title, formula, _readable(integrand), result,
        _parts(rule), [_convert(child) for child in _children(rule)],
    )


def _value_at(antiderivative: sp.Expr, x: sp.Symbol, point: sp.Expr) -> sp.Expr:
    """F 在上下限的值；上下限為無窮大時改用極限。"""
    return sp.limit(antiderivative, x, point) if point.is_infinite else antiderivative.subs(x, point)


def build_integral_steps(
    f: sp.Expr, x: sp.Symbol, lower: sp.Expr | None = None, upper: sp.Expr | None = None
) -> tuple[SolutionStep, sp.Expr] | None:
    """產生積分步驟，並回傳步驟算出的結果（供 Engine 比對是否與 sp.integrate 一致）。

    不定積分：回傳反導函數的步驟樹。
    定積分：外層加一步「微積分基本定理」（上下限有無窮大時為「瑕積分」）。
    SymPy 無法逐步積分時回傳 None。
    """
    rule = mi.integral_steps(f, x)
    if _has_unknown(rule):
        return None
    tree = _convert(rule)
    antiderivative = _readable(rule.eval())
    if lower is None or upper is None:
        return tree, antiderivative
    at_upper, at_lower = _value_at(antiderivative, x, upper), _value_at(antiderivative, x, lower)
    value = sp.simplify(at_upper - at_lower)
    improper = lower.is_infinite or upper.is_infinite
    code, title, formula = (
        ("improper_integral", "瑕積分（以極限計算）", "∫ₐ^∞ f(x) dx = lim_{t→∞} F(t) − F(a)")
        if improper
        else ("fundamental_theorem", "微積分基本定理", "∫ₐᵇ f(x) dx = F(b) − F(a)")
    )
    parts = {"F(x)": antiderivative, "F(b)": at_upper, "F(a)": at_lower}
    return make_step(code, title, formula, sp.Integral(f, (x, lower, upper)), value, parts, (tree,)), value


def integral_steps(
    f: sp.Expr, x: sp.Symbol, lower: sp.Expr | None = None, upper: sp.Expr | None = None
) -> SolutionStep | None:
    """產生積分的解題步驟；無法逐步積分時回傳 None。"""
    built = build_integral_steps(f, x, lower, upper)
    return None if built is None else built[0]
