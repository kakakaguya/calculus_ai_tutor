"""代數運算：化簡、展開、因式分解、解方程式、代入、數值計算。

每個公開函式都回傳 Outcome；可預期的失敗以 EngineFailure 拋出，
由 worker 統一轉換成 EngineResult。
"""

from functools import partial
from typing import Any

import sympy as sp

from mathcore.engine.common import (
    EngineFailure,
    Outcome,
    check_int,
    parse,
    parse_value,
    resolve_variable,
    symbol_named,
    to_text,
)
from mathcore.schema import ErrorType
from mathcore.verifier import checks, solution_checks

MAX_PRECISION = 100  # 數值計算的最大有效位數
# 數值求根的起始點：-10 到 10，每 0.5 一個
_NUMERIC_STARTS = [sp.Rational(n, 2) for n in range(-20, 21)]
_ROOT_TOLERANCE = 1e-9  # 兩個數值解差距小於此值視為同一個解


def simplify(expression: str, functions: tuple[str, ...] = ()) -> Outcome:
    """化簡運算式，例如 sin(x)^2 + cos(x)^2 → 1。"""
    parsed = parse(expression, functions)
    value = sp.simplify(parsed.expr)
    return Outcome(value, parsed.warnings, check=partial(checks.verify_equivalent, value, parsed.expr))


def expand(expression: str, functions: tuple[str, ...] = ()) -> Outcome:
    """展開運算式，例如 (x+1)^2 → x^2 + 2x + 1。"""
    parsed = parse(expression, functions)
    value = sp.expand(parsed.expr)
    return Outcome(value, parsed.warnings, check=partial(checks.verify_equivalent, value, parsed.expr))


def factor(expression: str, functions: tuple[str, ...] = ()) -> Outcome:
    """在有理數範圍內因式分解，例如 x^2 - 4 → (x - 2)(x + 2)。"""
    parsed = parse(expression, functions)
    value = sp.factor(parsed.expr)
    return Outcome(value, parsed.warnings, check=partial(checks.verify_equivalent, value, parsed.expr))


def substitution_map(mapping: dict[str, Any] | None) -> dict[sp.Symbol, sp.Expr]:
    """把 {"x": "2", "y": "pi"} 轉成 SymPy 的 {變數: 值}；格式不對時回報 INVALID_ARGUMENT。"""
    if mapping is None:
        return {}
    if not isinstance(mapping, dict):
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, "substitutions 必須是 {變數: 值} 的對應")
    return {symbol_named(name): parse_value(value) for name, value in mapping.items()}


def substitute(expression: str, substitutions: dict[str, Any], functions: tuple[str, ...] = ()) -> Outcome:
    """把變數代換成指定的值或式子，例如 x^2 + y 代入 {x: 2} → y + 4。

    所有代換同時進行（simultaneous），例如 {x: y, y: x} 會正確交換兩個變數。
    結果仍是符號式子；要算出數值請用 evaluate。
    """
    parsed = parse(expression, functions)
    mapping = substitution_map(substitutions)
    value = parsed.expr.subs(mapping, simultaneous=True)
    # 驗證：逐一代入（xreplace）的結果應與同時代入一致
    expected = parsed.expr.xreplace(mapping)
    details = {"substitutions": {k: str(v) for k, v in substitutions.items()}}
    return Outcome(value, parsed.warnings, details, partial(checks.verify_equivalent, value, expected))


def evaluate(
    expression: str,
    substitutions: dict[str, Any] | None = None,
    precision: int = 15,
    functions: tuple[str, ...] = (),
) -> Outcome:
    """代入數值後算出近似值，例如 sqrt(2) → 1.41421356237310。

    substitutions：各變數的值，例如 {"x": "3"}
    precision：有效位數，1 到 100

    可能的錯誤：
    - 還有變數沒給值 → MISSING_VARIABLE
    - 代入後除以零（例如 1/x 代入 x=0）→ DIVISION_BY_ZERO
    - 結果無定義或不是實數（例如 sqrt(x) 代入 x=-1）→ DOMAIN_ERROR
    details["exact"] 保留代入後、轉成小數前的精確值。
    """
    check_int(precision, "precision", 1, MAX_PRECISION)
    parsed = parse(expression, functions)
    exact = parsed.expr.subs(substitution_map(substitutions), simultaneous=True)
    if exact.free_symbols:
        missing = ", ".join(sorted(str(s) for s in exact.free_symbols))
        raise EngineFailure(ErrorType.MISSING_VARIABLE, f"缺少變數的值：{missing}")
    if exact.has(sp.zoo):
        raise EngineFailure(ErrorType.DIVISION_BY_ZERO, "代入後出現除以零")
    value = sp.N(exact, precision)
    if value is sp.nan or value.has(sp.nan):
        raise EngineFailure(ErrorType.DOMAIN_ERROR, "代入的值不在定義域內，結果無定義")
    if value.is_real is False:
        raise EngineFailure(ErrorType.DOMAIN_ERROR, f"結果不是實數（{value}），代入的值不在實數定義域內")
    return Outcome(value, parsed.warnings, {"exact": to_text(exact)}, partial(checks.verify_evaluation, exact, value, precision))


def _numeric_roots(equation: sp.Expr, x: sp.Symbol, domain: sp.Set) -> list[sp.Float]:
    """用牛頓法從多個起始點搜尋實數根（SymPy 求不出解析解時的補救方法）。

    只在 -10 到 10 附近搜尋，因此可能漏掉範圍外的根；
    只保留落在 domain（題目條件）內的實數根，並去除重複、由小到大排序。
    """
    f = equation.lhs - equation.rhs if isinstance(equation, sp.Equality) else equation
    roots: list[sp.Float] = []
    for start in _NUMERIC_STARTS:
        try:
            root = sp.nsolve(f, x, start)
        except (ValueError, ZeroDivisionError, TypeError):
            continue  # 這個起始點沒有收斂，換下一個
        if not root.is_real or domain.contains(root) is not sp.true:
            continue
        if all(abs(root - known) > _ROOT_TOLERANCE for known in roots):
            roots.append(root)
    return sorted(roots)


def _restricted_domain(x: sp.Symbol, conditions: tuple[str, ...] | list[str], functions: tuple[str, ...]) -> sp.Set:
    """把題目條件（例如 ["x > 0"]）轉成解的範圍：實數集合與每個條件的交集。"""
    domain: sp.Set = sp.S.Reals
    for condition in conditions:
        relation = parse(condition, functions, allow_relational=True).expr
        # 連續不等式（例如 0 <= x < 2*pi）會解析成 And，逐一取交集
        for part in relation.args if isinstance(relation, sp.And) else (relation,):
            domain = domain.intersect(sp.solveset(part, x, sp.S.Reals))
    return domain


def _solve_single(parsed_expr: sp.Basic, variable: str | None, conditions, functions, warnings: list[str]) -> Outcome:
    """解單一方程式或不等式（在實數範圍、並符合題目條件）。

    - 沒有等號：視為「運算式 = 0」並提醒
    - 有限個解：details["solutions"] 依大小排序列出
    - 無實數解：solutions 為空，並提醒
    - 區間或週期解（不等式、sin(x)=0）：結果為解集合本身
    - 求不出解析解：改用數值求根；數值方法也找不到時回報 UNEVALUATED_RESULT
    """
    if not isinstance(parsed_expr, (sp.Rel, sp.And)):
        warnings.append("未給等號，視為「運算式 = 0」")
    x = resolve_variable(parsed_expr, variable)
    domain = _restricted_domain(x, conditions, functions)
    solution = sp.solveset(parsed_expr, x, domain)
    details: dict[str, Any] = {"variable": str(x), "domain": to_text(domain)}
    if isinstance(solution, sp.ConditionSet):
        # 只有等式（或視為 = 0 的式子）能用數值求根，不等式不行
        roots = _numeric_roots(parsed_expr, x, domain) if not isinstance(parsed_expr, (sp.And, sp.Rel)) or isinstance(parsed_expr, sp.Equality) else []
        if not roots:
            raise EngineFailure(ErrorType.UNEVALUATED_RESULT, "無法求解此方程式", result=solution, fallback="unevaluated_expression")
        warnings.append("無法求得解析解，以下為數值解（在 -10 到 10 附近搜尋，可能不完整）")
        numeric = sp.FiniteSet(*roots)
        check = partial(solution_checks.verify_solution_set, parsed_expr, x, domain, numeric)
        return Outcome(numeric, tuple(warnings), {**details, "solutions": [to_text(r) for r in roots], "exact": False}, check)
    check = partial(solution_checks.verify_solution_set, parsed_expr, x, domain, solution)
    if isinstance(solution, sp.FiniteSet):
        ordered = sorted(solution, key=lambda s: sp.N(s)) if all(s.is_real for s in solution) else list(solution)
        if not ordered:
            warnings.append("無實數解")
        return Outcome(solution, tuple(warnings), {**details, "solutions": [to_text(s) for s in ordered]}, check)
    if solution is sp.S.EmptySet:
        warnings.append("無實數解")
        return Outcome(solution, tuple(warnings), {**details, "solutions": []}, check)
    return Outcome(solution, tuple(warnings), details, check)


def _solve_system(parsed: list[sp.Basic], variables: list[str] | None, warnings: list[str]) -> Outcome:
    """解聯立方程式。

    variables 沒給時，使用所有方程式中出現的變數。
    details["solutions"] 為解的列表，每組解是 {變數: 值}，例如 [{"x": "2", "y": "1"}]。
    目前不支援聯立不等式（回報 UNSUPPORTED_OPERATION）。
    """
    if any(isinstance(p, sp.Rel) and not isinstance(p, sp.Equality) for p in parsed):
        raise EngineFailure(ErrorType.UNSUPPORTED_OPERATION, "目前不支援聯立不等式")
    symbols = [symbol_named(v) for v in variables] if variables else sorted(
        set().union(*(p.free_symbols for p in parsed)), key=str
    )
    solutions = sp.solve(parsed, symbols, dict=True)
    if not solutions:
        warnings.append("聯立方程式無解")
    as_text = [{str(k): to_text(v) for k, v in solution.items()} for solution in solutions]
    check = partial(solution_checks.verify_system, parsed, solutions)
    return Outcome(sp.Tuple(*[sp.Dict(s) for s in solutions]), tuple(warnings), {"solutions": as_text}, check)


def solve(
    expression: str | list[str],
    variables: str | list[str] | None = None,
    conditions: tuple[str, ...] | list[str] = (),
    functions: tuple[str, ...] = (),
) -> Outcome:
    """解方程式、不等式或聯立方程式。

    expression：一個字串（單一方程式／不等式），或字串列表（聯立方程式），
                例如 "x^2 = 4"、"x^2 - 4 >= 0"、["x + y = 3", "x - y = 1"]
    variables：未知數，單一方程式可不填（自動判斷）
    conditions：題目條件，例如 ["x > 0"]，只保留符合條件的解（目前只用於單一方程式）
    """
    texts = [expression] if isinstance(expression, str) else list(expression)
    if not texts:
        raise EngineFailure(ErrorType.INVALID_ARGUMENT, "沒有提供方程式")
    parsed = [parse(text, functions, allow_relational=True) for text in texts]
    warnings = [w for p in parsed for w in p.warnings]
    if len(parsed) == 1:
        variable = variables[0] if isinstance(variables, list) and variables else variables
        return _solve_single(parsed[0].expr, variable, conditions, functions, warnings)
    names = [variables] if isinstance(variables, str) else variables
    return _solve_system([p.expr for p in parsed], names, warnings)
