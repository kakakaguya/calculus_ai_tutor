"""方程式與不等式解的驗證：把解代回原式，確認是否成立。

注意：代入法只能確認「給出的解都成立」，無法確認有沒有遺漏其他解；
「無解」也無法用代入法驗證。這些限制都會寫在驗證說明中。
"""

from typing import Literal

import sympy as sp

from mathcore.schema import VerificationResult
from mathcore.verifier import decision
from mathcore.verifier.symbolic import symbolic_zero

RootCheck = Literal["proven", "numeric", "wrong", "outside"]
_RESIDUAL_TOLERANCE = 1e-10
_IMAGESET_SAMPLES = (-1, 0, 1)  # 週期解只抽查這幾個整數 n 對應的解
_INEQUALITY_PROBES = [sp.Integer(v) for v in (-100, -10, -1, 0, 1, 10, 100)] + [sp.Rational(1, 2), -sp.Rational(1, 2)]
_COMPLETENESS_NOTE = "（代入法無法確認是否遺漏其他解）"


def _residual(relation: sp.Basic) -> sp.Expr:
    """方程式 a = b → a - b；沒有等號的式子視為「式子 = 0」。"""
    return relation.lhs - relation.rhs if isinstance(relation, sp.Equality) else relation


def _check_root(residual: sp.Expr, substitution: dict[sp.Symbol, sp.Expr], domain: sp.Set | None, value: sp.Expr | None) -> RootCheck:
    """代入一組解：先確認在題目條件內，再確認代入後為 0（符號證明或數值誤差夠小）。"""
    if domain is not None and value is not None and domain.contains(value) is sp.false:
        return "outside"
    leftover = residual.subs(substitution)
    # 解含浮點數（數值解）時，就算代回剛好得到 0 也只是數值證據，不算符號證明
    is_approximate = any(v.has(sp.Float) for v in map(sp.sympify, substitution.values()))
    if not is_approximate and symbolic_zero(leftover) is True:
        return "proven"
    number = sp.N(leftover, 30)
    if number.is_number and number.is_finite and abs(number) < _RESIDUAL_TOLERANCE:
        return "numeric"
    return "wrong"


def _summarize(checks: dict[str, RootCheck], method: str) -> VerificationResult:
    """把每個解的檢查結果彙整成驗證狀態。"""
    outside = [label for label, c in checks.items() if c == "outside"]
    wrong = [label for label, c in checks.items() if c == "wrong"]
    if outside:
        return decision.failed(method, f"解 {outside[0]} 不符合題目條件")
    if wrong:
        return decision.failed(method, f"代入 {wrong[0]} 後等式不成立")
    if all(c == "proven" for c in checks.values()):
        return decision.verified(method, f"代入每個解後等式都成立{_COMPLETENESS_NOTE}")
    return decision.partial(method, f"代入後誤差極小，但部分解為數值近似，無法以符號證明{_COMPLETENESS_NOTE}")


def _imageset_elements(solution: sp.Set) -> list[sp.Expr] | None:
    """從週期解集合（ImageSet 或其聯集）抽出幾個元素；不是這種集合時回傳 None。"""
    parts = solution.args if isinstance(solution, sp.Union) else (solution,)
    if not all(isinstance(part, sp.ImageSet) for part in parts):
        return None
    return [part.lamda(n) for part in parts for n in _IMAGESET_SAMPLES]


def _inequality_probes(solution: sp.Set) -> list[sp.Expr]:
    """不等式的取樣點：解集合每個端點本身、端點附近（±0.001、±0.5），再加上幾個固定點。"""
    probes = list(_INEQUALITY_PROBES)
    for endpoint in solution.boundary if isinstance(solution.boundary, sp.FiniteSet) else []:
        if endpoint.is_finite and endpoint.is_real:
            probes.extend(endpoint + offset for offset in (0, sp.Rational(1, 1000), -sp.Rational(1, 1000), sp.Rational(1, 2), -sp.Rational(1, 2)))
    return probes


def _verify_inequality(relation: sp.Basic, x: sp.Symbol, domain: sp.Set, solution: sp.Set) -> VerificationResult:
    """取樣檢查：每個點「在解集合內」必須等於「代入後不等式成立」。"""
    method = "sample_point_consistency"
    agreed = 0
    for probe in _inequality_probes(solution):
        if domain.contains(probe) is not sp.true:
            continue
        holds, inside = relation.subs(x, probe), solution.contains(probe)
        if holds not in (sp.true, sp.false) or inside not in (sp.true, sp.false):
            continue
        if holds != inside:
            state = "成立" if holds == sp.true else "不成立"
            return decision.failed(method, f"{x} = {probe} 時不等式{state}，但解集合的判斷相反")
        agreed += 1
    if agreed >= 3:
        return decision.partial(method, f"取樣 {agreed} 個點（含端點）檢查一致（取樣檢查，不是證明）")
    return decision.unable(method, "可用的取樣點不足")


def verify_solution_set(relation: sp.Basic, x: sp.Symbol, domain: sp.Set, solution: sp.Set) -> VerificationResult:
    """驗證單一方程式／不等式的解集合。

    relation：原方程式（Eq）、不等式，或視為「= 0」的式子
    domain：題目條件限制的範圍（例如 x > 0）
    solution：要驗證的解集合（有限個解、區間、週期解、空集合）
    """
    method = "substitution"
    if solution is sp.S.EmptySet:
        return decision.unable(method, "代入法無法驗證「無解」")
    if isinstance(relation, (sp.Rel, sp.And)) and not isinstance(relation, sp.Equality):
        return _verify_inequality(relation, x, domain, solution)
    residual = _residual(relation)
    if isinstance(solution, sp.FiniteSet):
        return _summarize({str(v): _check_root(residual, {x: v}, domain, v) for v in solution}, method)
    elements = _imageset_elements(solution)
    if elements is None:
        return decision.unable(method, f"目前無法自動驗證這種解集合（{type(solution).__name__}）")
    checks = {str(v): _check_root(residual, {x: v}, None, v) for v in elements}
    result = _summarize(checks, method)
    if result.status.value == "failed":
        return result
    return decision.partial(method, f"週期解抽查 {len(elements)} 個元素，代入後都成立（抽查，不是證明）")


def verify_system(equations: list[sp.Basic], solutions: list[dict[sp.Symbol, sp.Expr]]) -> VerificationResult:
    """驗證聯立方程式：每組解代入每個方程式都必須成立。"""
    method = "substitution"
    if not solutions:
        return decision.unable(method, "代入法無法驗證「無解」")
    checks: dict[str, RootCheck] = {}
    for solution in solutions:
        label = ", ".join(f"{k}={v}" for k, v in solution.items())
        results = [_check_root(_residual(eq), solution, None, None) for eq in equations]
        checks[label] = "wrong" if "wrong" in results else ("numeric" if "numeric" in results else "proven")
    return _summarize(checks, method)
