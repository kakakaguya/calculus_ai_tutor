"""驗證「以文字給出」的答案（在沙箱子程序內執行）。

答案可能來自 LLM 或學生，因此一律用安全解析器讀取，不使用 eval。
依 EngineResult.arguments 重建原題目，再交給 checks／solution_checks 驗證。
答案含解析器不認得的寫法（例如 Derivative、Interval）時，回報無法驗證。
"""

from typing import Any

import sympy as sp

from mathcore.engine.algebra import _restricted_domain, substitution_map
from mathcore.engine.calculus import _DIRECTIONS
from mathcore.engine.common import EngineFailure, parse, parse_value, resolve_variable, symbol_named
from mathcore.engine import multivariable
from mathcore.engine.implicit import dependent_as_symbol, equation_sides, independent_variable, point_map
from mathcore.parsing import ExpressionParseError
from mathcore.schema import EngineResult, Operation, VerificationResult
from mathcore.verifier import checks, decision, solution_checks
from mathcore.verifier.budget import run_with_budget


def _derivative(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    f = parse(args["expression"], functions).expr
    x = resolve_variable(f, args.get("variable"))
    claimed = parse(result.result, functions).expr
    return checks.verify_derivative(f, x, args.get("order", 1), claimed)


def _implicit(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    y = symbol_named(args.get("dependent", "y"))
    lhs, rhs = (dependent_as_symbol(side, y) for side in equation_sides(parse(args["expression"], functions, allow_relational=True).expr))
    x = independent_variable(lhs - rhs, y, args.get("variable"))
    claimed = parse(result.result, functions).expr
    order = args.get("order", 1)
    point = point_map(args.get("point"), x, y)
    if point is None:
        return checks.verify_implicit_derivative(lhs - rhs, x, y, order, claimed)
    if "general" not in result.details:
        return decision.unable("substitution", "缺少導數的式子（details.general），無法驗證")
    general = parse(result.details["general"], functions).expr
    return checks.verify_implicit_at_point(lhs - rhs, x, y, order, general, point, claimed)


def _multivariable(args: dict[str, Any], functions: list[str]) -> tuple[sp.Expr, tuple[sp.Symbol, ...], dict | None]:
    f = parse(args["expression"], functions).expr
    xs = multivariable.variables_of(f, args.get("variables"))
    return f, xs, multivariable.point_of(args.get("point"), xs)


def _gradient(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    if not isinstance(result.details.get("components"), list):
        return decision.unable("none", "缺少梯度的分量（details.components），無法驗證")
    f, xs, point = _multivariable(args, functions)
    components = tuple(parse(c, functions).expr for c in result.details["components"])
    return checks.verify_gradient(f, xs, components, point)


def _directional(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    f, xs, point = _multivariable(args, functions)
    unit = multivariable.unit_vector(args.get("vector"), len(xs))[2]
    return checks.verify_directional_derivative(f, xs, unit, parse(result.result, functions).expr, point)


def _integral(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    f = parse(args["expression"], functions).expr
    x = resolve_variable(f, args.get("variable"))
    claimed = parse_value(result.result, functions)
    if args.get("lower") is None:
        return checks.verify_antiderivative(f, x, claimed)
    return checks.verify_definite_integral(f, x, parse_value(args["lower"]), parse_value(args["upper"]), claimed)


def _limit(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    f = parse(args["expression"], functions).expr
    x = resolve_variable(f, args.get("variable"))
    direction = _DIRECTIONS.get(args.get("direction"), "+-")
    return checks.verify_limit(f, x, parse_value(args.get("point", "0")), direction, parse_value(result.result))


def _series(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    if "polynomial" not in result.details:
        return decision.unable("remainder_order_check", "缺少展開多項式（details.polynomial），無法驗證")
    f = parse(args["expression"], functions).expr
    x = resolve_variable(f, args.get("variable"))
    point, order = parse_value(args.get("point", "0")), args.get("order", 6)
    polynomial = parse(result.details["polynomial"], functions).expr
    return checks.verify_series(f, x, point, order, polynomial + sp.O((x - point) ** order, (x, point)))


def _equivalent(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    original = parse(args["expression"], functions).expr
    if result.operation is Operation.SUBSTITUTE:
        original = original.subs(substitution_map(args.get("substitutions")), simultaneous=True)
    return checks.verify_equivalent(parse(result.result, functions).expr, original)


def _evaluation(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    exact = parse(args["expression"], functions).expr.subs(substitution_map(args.get("substitutions")), simultaneous=True)
    return checks.verify_evaluation(exact, parse_value(result.result), args.get("precision", 15))


def _solutions(result: EngineResult, args: dict[str, Any], functions: list[str]) -> VerificationResult:
    if "solutions" not in result.details:
        return decision.unable("substitution", "解集合不是有限個解（例如區間），目前無法從文字驗證")
    expression = args["expression"]
    if isinstance(expression, list) and len(expression) > 1:
        equations = [parse(e, functions, allow_relational=True).expr for e in expression]
        solutions = [
            {resolve_variable(sp.Integer(0), name): parse_value(value) for name, value in solution.items()}
            for solution in result.details["solutions"]
        ]
        return solution_checks.verify_system(equations, solutions)
    text = expression[0] if isinstance(expression, list) else expression
    relation = parse(text, functions, allow_relational=True).expr
    variables = args.get("variables")
    x = resolve_variable(relation, variables[0] if isinstance(variables, list) and variables else variables)
    domain = _restricted_domain(x, args.get("conditions", ()), tuple(functions))
    claimed = sp.FiniteSet(*[parse_value(s, functions) for s in result.details["solutions"]])
    return solution_checks.verify_solution_set(relation, x, domain, claimed)


_VERIFIERS = {
    Operation.DIFFERENTIATE: _derivative,
    Operation.IMPLICIT_DIFFERENTIATE: _implicit,
    Operation.GRADIENT: _gradient,
    Operation.DIRECTIONAL_DERIVATIVE: _directional,
    Operation.INTEGRATE: _integral,
    Operation.LIMIT: _limit,
    Operation.SERIES: _series,
    Operation.SIMPLIFY: _equivalent,
    Operation.EXPAND: _equivalent,
    Operation.FACTOR: _equivalent,
    Operation.SUBSTITUTE: _equivalent,
    Operation.EVALUATE: _evaluation,
    Operation.SOLVE: _solutions,
}


def _verify(result: EngineResult) -> VerificationResult:
    """依運算類型重建題目並驗證；答案或題目無法解析時回報無法驗證。"""
    args = result.arguments
    if "expression" not in args:
        return decision.unable("none", "缺少原題目（arguments.expression），無法驗證")
    functions = list(args.get("functions", ()))
    try:
        return _VERIFIERS[result.operation](result, args, functions)
    except (ExpressionParseError, EngineFailure) as exc:
        return decision.unable("none", f"無法解析題目或答案：{exc}")


def run(result_payload: dict[str, Any]) -> dict[str, Any]:
    """沙箱進入點：驗證一個 EngineResult（以 dict 傳入、以 dict 傳回）。"""
    result = EngineResult.model_validate(result_payload)
    return run_with_budget(lambda: _verify(result)).model_dump(mode="json")


def _equivalence(expression_a: str, expression_b: str, conditions: list[str], functions: list[str]) -> VerificationResult:
    try:
        a = parse(expression_a, functions).expr
        b = parse(expression_b, functions).expr
        symbols = sorted(a.free_symbols | b.free_symbols, key=str)
        domain = _restricted_domain(symbols[0], conditions, tuple(functions)) if conditions and len(symbols) == 1 else None
    except (ExpressionParseError, EngineFailure) as exc:
        return decision.unable("none", f"無法解析式子：{exc}")
    return checks.verify_equivalent(a, b, domain)


def run_equivalence(expression_a: str, expression_b: str, conditions: list[str], functions: list[str]) -> dict[str, Any]:
    """沙箱進入點：檢查兩個式子是否等價。"""
    return run_with_budget(lambda: _equivalence(expression_a, expression_b, conditions, functions)).model_dump(mode="json")
