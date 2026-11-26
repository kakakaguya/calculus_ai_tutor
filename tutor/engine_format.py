"""把計算引擎的結果整理成給學生看的 Markdown（數學式用 \\( \\) 與 $$，前端由 MathJax 顯示）。

這裡只做固定格式的排版，不經過 LLM 改寫：題目理解、答案、解題步驟、驗證狀態、注意事項。
"""

import sympy as sp

from mathcore.llm.parser import ParseOutcome
from mathcore.llm.planner import PlanOutcome, PlanStatus, readable_text
from mathcore.parsing import ExpressionParseError, make_symbol, parse_expression
from mathcore.printing import to_latex
from mathcore.schema import RELATIONAL_OPERATIONS, EngineResult, ErrorType, Operation, ParsedProblem, SolutionStep, VerificationResult

OPERATION_NAMES = {
    Operation.DIFFERENTIATE: "微分",
    Operation.IMPLICIT_DIFFERENTIATE: "隱函數微分",
    Operation.GRADIENT: "梯度",
    Operation.DIRECTIONAL_DERIVATIVE: "方向導數",
    Operation.INTEGRATE: "積分",
    Operation.LIMIT: "極限",
    Operation.SERIES: "級數展開",
    Operation.SIMPLIFY: "化簡",
    Operation.EXPAND: "展開",
    Operation.FACTOR: "因式分解",
    Operation.SOLVE: "解方程式",
    Operation.SUBSTITUTE: "代入",
    Operation.EVALUATE: "數值計算",
}
_VERIFICATION_LABELS = {
    "verified": "✅ 已驗證",
    "partially_verified": "☑️ 部分驗證（數值檢查）",
    "unable_to_verify": "⚠️ 無法自動驗證，請自行核對",
    "failed": "❌ 驗證未通過，這個答案可能有誤",
}
_TRIVIAL_STEPS = {"constant", "identity"}  # 「常數的導數是 0」這類步驟對學生沒有幫助
_MAX_STEP_DEPTH = 4
_HIDDEN_WARNINGS = ("e 解讀為自然常數",)  # 題目寫 eˣ 時一定會出現，對學生只是雜訊
_INDENT = "　"
_APPROX_DIGITS = 4
# 「為什麼」說明的標記：前端會把它變成可以展開的按鈕（不用大括號，因為 LaTeX 本身就有 }}）
WHY_OPEN, WHY_CLOSE = "⟪why⟫", "⟪/why⟫"


def _why(reason: str) -> str:
    text = " ".join(reason.split())
    return f" {WHY_OPEN}{text}{WHY_CLOSE}" if text else ""


def _approximation(texts: list[str]) -> str:
    """數值結果附上近似值，方便比較大小（全部是整數或含變數時不顯示）。"""
    numbers = []
    for text in texts:
        try:
            value = parse_expression(text).expr
        except ExpressionParseError:
            return ""
        if not (value.is_number and value.is_finite and value.is_real):
            return ""
        numbers.append(value)
    if not numbers or all(n.is_Integer for n in numbers):
        return ""
    shown = ", ".join(str(n) if n.is_Integer else str(sp.N(n, _APPROX_DIGITS)) for n in numbers)
    return f" \\(\\approx {shown}\\)"


def _latex(text: str, problem: ParsedProblem | None = None, relational: bool = False) -> str:
    """文字式子 → LaTeX；無法解析時保留原文。"""
    functions = list((problem.parameters if problem else {}).get("functions", ()))
    try:
        return to_latex(parse_expression(text, functions=functions, allow_relational=relational).expr)
    except ExpressionParseError:
        return text


def _variable(problem: ParsedProblem) -> sp.Symbol:
    return make_symbol(problem.variables[0] if problem.variables else "x")


def _bound(text: object) -> sp.Expr:
    return parse_expression(str(text)).expr


def _implicit_symbol(problem: ParsedProblem, result: EngineResult | None = None) -> str:
    """隱函數微分要求的導數：\\frac{dy}{dx} 或 \\frac{d^{2}y}{dx^{2}}。"""
    details = result.details if result is not None else {}
    params = problem.parameters
    x = details.get("variable") or (problem.variables[0] if problem.variables else "x")
    y = details.get("dependent") or params.get("dependent") or (problem.variables[1] if len(problem.variables) > 1 else "y")
    order = details.get("order") or params.get("order", 1)
    if order == 1:
        return f"\\frac{{d{y}}}{{d{x}}}"
    return f"\\frac{{d^{{{order}}}{y}}}{{d{x}^{{{order}}}}}"


def _implicit_point(problem: ParsedProblem) -> str:
    """隱函數微分指定的點，例如 (1, 2)；沒有指定點時回傳空字串。"""
    point = problem.parameters.get("point")
    if not isinstance(point, dict) or len(point) != 2:
        return ""
    x = problem.variables[0] if problem.variables else "x"
    ordered = [point[x], *(v for k, v in point.items() if k != x)] if x in point else list(point.values())
    return f"({', '.join(_latex(str(v)) for v in ordered)})"


def _implicit_answer(problem: ParsedProblem, result: EngineResult) -> str:
    """一般式 dy/dx = …；有指定點時再加上該點的值。"""
    symbol = _implicit_symbol(problem, result)
    point = _implicit_point(problem)
    if not point or "general" not in result.details:
        return f"{symbol} = {result.latex}"
    general = _latex(result.details["general"])
    return f"{symbol} = {general}\n$$\n\n$$\n\\left.{symbol}\\right|_{{{point}}} = {result.latex}"


def _vector_latex(components: list) -> str:
    return "\\left(" + ", ".join(_latex(str(c)) for c in components) + "\\right)"


def _multi_point(problem: ParsedProblem) -> str:
    """梯度、方向導數指定的點，依 variables 的順序，例如 (1, 1)；沒有指定點時回傳空字串。"""
    point = problem.parameters.get("point")
    if not isinstance(point, dict) or not point:
        return ""
    order = [v for v in problem.variables if v in point] or list(point)
    return "(" + ", ".join(_latex(str(point[name])) for name in order) + ")"


def _multivariable_task(problem: ParsedProblem, f_latex: str) -> str:
    point = _multi_point(problem)
    where = f"在點 \\({point}\\) " if point else ""
    if problem.operation is Operation.GRADIENT:
        return f"求 \\(f = {f_latex}\\) {where}的梯度 \\(\\nabla f\\)"
    vector = problem.parameters.get("vector") or []
    plain = "(" + ", ".join(_latex(str(c)) for c in vector) + ")"
    return f"求 \\(f = {f_latex}\\) {where}沿 \\(\\mathbf{{v}} = {plain}\\) 方向的方向導數 \\(D_{{\\mathbf{{u}}}} f\\)"


def _approximate_latex(text: str | None) -> str:
    """數值結果（非整數）的近似值，放在 $$ 區塊裡用。"""
    try:
        value = parse_expression(str(text)).expr
    except ExpressionParseError:
        return ""
    if not (value.is_number and value.is_real and value.is_finite) or value.is_Integer:
        return ""
    return f" \\approx {sp.N(value, _APPROX_DIGITS)}"


def _multivariable_answer(problem: ParsedProblem, result: EngineResult) -> str:
    """梯度：∇f(P) = (…)；方向導數另外列出單位向量與 D_u f(P)。"""
    point = _multi_point(problem)
    at = point if point else ""
    if problem.operation is Operation.GRADIENT:
        return f"\\nabla f{at} = {_vector_latex(result.details.get('components', []))}"
    lines = [
        f"\\nabla f{at} = {_vector_latex(result.details.get('gradient', []))}",
        f"\\mathbf{{u}} = {_vector_latex(result.details.get('unit_vector', []))}",
        f"D_{{\\mathbf{{u}}}} f{at} = {result.latex}{_approximate_latex(result.result)}",
    ]
    return "\n$$\n\n$$\n".join(lines)


def task_description(problem: ParsedProblem) -> str:
    """「我理解的題目」：用一個數學式呈現要做的運算。"""
    params = problem.parameters
    relational = problem.operation in RELATIONAL_OPERATIONS
    try:
        expr = parse_expression(problem.expression, functions=list(params.get("functions", ())), allow_relational=relational).expr
        x = _variable(problem)
        if problem.operation is Operation.DIFFERENTIATE:
            order = params.get("order", 1)
            power = f"^{{{order}}}" if order != 1 else ""
            return f"\\(\\frac{{d{power}}}{{d {to_latex(x)}{power}}}\\left({to_latex(expr)}\\right)\\)"
        if problem.operation in (Operation.GRADIENT, Operation.DIRECTIONAL_DERIVATIVE):
            return _multivariable_task(problem, to_latex(expr))
        if problem.operation is Operation.IMPLICIT_DIFFERENTIATE:
            point = _implicit_point(problem)
            where = f" 在點 \\({point}\\) 的值" if point else ""
            return f"由 \\({to_latex(expr)}\\) 求 \\({_implicit_symbol(problem)}\\){where}"
        if problem.operation is Operation.INTEGRATE:
            limits = (x, _bound(params["lower"]), _bound(params["upper"])) if "lower" in params else x
            return f"\\({to_latex(sp.Integral(expr, limits))}\\)"
        if problem.operation is Operation.LIMIT:
            direction = params.get("direction") or "+-"
            return f"\\({to_latex(sp.Limit(expr, x, _bound(params.get('point', '0')), dir=direction))}\\)"
        if problem.operation is Operation.SERIES:
            return f"\\({to_latex(expr)}\\) 在 \\({x} = {to_latex(_bound(params.get('point', '0')))}\\) 的泰勒展開"
        conditions = "，".join(f"\\({_latex(c, problem, True)}\\)" for c in problem.conditions)
        suffix = f"（條件：{conditions}）" if conditions else ""
        return f"{OPERATION_NAMES[problem.operation]} \\({to_latex(expr)}\\){suffix}"
    except (ExpressionParseError, KeyError, ValueError, TypeError):
        return f"{OPERATION_NAMES[problem.operation]} `{problem.expression}`"


def format_steps(steps: tuple[SolutionStep, ...]) -> list[str]:
    """把步驟樹攤平成清單（前端的 Markdown 不支援巢狀清單，用全形空白表示層次）。"""
    lines: list[str] = []

    def walk(step: SolutionStep, depth: int) -> None:
        if step.rule in _TRIVIAL_STEPS or depth > _MAX_STEP_DEPTH:
            return
        # 規則的公式（step.formula）不顯示：步驟名稱和「為什麼？」說明已經足夠，公式反而讓畫面太雜
        result = f" → \\({step.result_latex}\\)" if step.result_latex else ""
        lines.append(f"- {_INDENT * depth}**{step.title}**：\\({step.expression_latex}\\){result}{_why(step.reason)}")
        for sub in step.substeps:
            walk(sub, depth + 1)

    for step in steps:
        walk(step, 0)
    return lines


def format_verification(verification: VerificationResult | None) -> str:
    if verification is None:
        return ""
    return f"**驗證**：{_VERIFICATION_LABELS[verification.status.value]}（{verification.details}）"


def _warnings(warnings: tuple[str, ...]) -> list[str]:
    shown = [w for w in warnings if not w.startswith(_HIDDEN_WARNINGS)]
    return ["**注意**", *[f"- {w}" for w in shown]] if shown else []


def _answer_line(problem: ParsedProblem, result: EngineResult) -> str:
    latex = result.latex or result.result or ""
    if problem.operation is Operation.INTEGRATE and "lower" not in problem.parameters:
        latex += " + C"
    if problem.operation is Operation.IMPLICIT_DIFFERENTIATE:
        latex = _implicit_answer(problem, result)
    if problem.operation in (Operation.GRADIENT, Operation.DIRECTIONAL_DERIVATIVE):
        latex = _multivariable_answer(problem, result)
    if problem.operation is Operation.SOLVE and result.details.get("solutions") == []:
        return "**答案**：在實數範圍內無解"
    return f"**答案**：\n\n$$\n{latex}\n$$"


def _failure_lines(result: EngineResult) -> list[str]:
    error = result.error
    if error.error_type is ErrorType.LIMIT_DOES_NOT_EXIST:
        sides = result.details
        detail = f"（左極限 \\({_latex(sides['left'])}\\)，右極限 \\({_latex(sides['right'])}\\)）" if "left" in sides else ""
        return [f"**答案**：極限不存在{detail}", "", error.message]
    return [f"**無法完成計算**：{error.message}", "", "可以換一種寫法再問一次，或切換到「教材講解」模式。"]


def format_single(problem: ParsedProblem, result: EngineResult, notes: tuple[str, ...] = ()) -> str:
    """單一運算的回答。"""
    lines = [f"**題目理解**：{task_description(problem)}", ""]
    if not result.success:
        return "\n".join(lines + _failure_lines(result))
    lines += [_answer_line(problem, result), ""]
    steps = format_steps(result.steps)
    if steps:
        lines += ["**解題步驟**", *steps, ""]
    verification = format_verification(result.verification)
    if verification:
        lines += [verification, ""]
    lines += _warnings(tuple(notes) + result.warnings)
    return "\n".join(lines).strip()


def format_clarification(outcome: ParseOutcome) -> str:
    """題意不清楚或缺少資訊時，列出要向學生確認的問題。"""
    lines = ["在計算之前，我需要先確認：", *[f"- {q}" for q in outcome.questions]]
    if outcome.problem is not None:
        lines += ["", f"如果照目前的理解，題目是：{task_description(outcome.problem)}"]
    lines += ["", "請補充說明後再問一次。"]
    return "\n".join(lines)


def _step_label(result: EngineResult) -> str:
    """複合題每一步的名稱，附上關鍵參數（階數、代入值、上下限、趨近值、條件）。"""
    args = result.arguments
    name = OPERATION_NAMES[result.operation]
    if result.operation is Operation.DIFFERENTIATE and args.get("order", 1) != 1:
        return f"{name}（{args['order']} 階）"
    if result.operation is Operation.IMPLICIT_DIFFERENTIATE and isinstance(args.get("point"), dict):
        pairs = "、".join(f"\\({k} = {_latex(str(v))}\\)" for k, v in args["point"].items())
        return f"{name}（在 {pairs}）"
    if result.operation in (Operation.SUBSTITUTE, Operation.EVALUATE) and args.get("substitutions"):
        pairs = "、".join(f"\\({k} = {_latex(str(v))}\\)" for k, v in args["substitutions"].items())
        return f"{name} {pairs}"
    if result.operation is Operation.INTEGRATE and args.get("lower") is not None:
        return f"{name}（\\({_latex(str(args['lower']))}\\) 到 \\({_latex(str(args['upper']))}\\)）"
    if result.operation is Operation.LIMIT:
        return f"{name}（\\({args.get('variable') or 'x'} \\to {_latex(str(args.get('point', '0')))}\\)）"
    if result.operation is Operation.SOLVE and args.get("conditions"):
        conditions = "，".join(f"\\({_latex(c, relational=True)}\\)" for c in args["conditions"])
        return f"{name}（{conditions}）"
    return name


def _compound_expression(result: EngineResult) -> str:
    """複合題步驟處理的式子；解方程式沒有等號時補上「= 0」。"""
    is_solve = result.operation is Operation.SOLVE
    latex = _latex(result.expression, relational=result.operation in RELATIONAL_OPERATIONS)
    if is_solve and not any(sign in result.expression for sign in "=<>"):
        latex += " = 0"
    return latex


def _compound_step_line(number: int, result: EngineResult, reason: str) -> str:
    values = result.details.get("solutions") if isinstance(result.details.get("solutions"), list) else [result.result or ""]
    approximation = _approximation([str(v) for v in values])
    return (
        f"{number}. {_step_label(result)}：\\({_compound_expression(result)}\\) → \\({result.latex}\\)"
        f"{approximation}{_why(reason)}"
    )


def _final_answer_lines(values: tuple[str, ...]) -> list[str]:
    if not values:
        return []
    return ["**最終答案**", *[f"- \\({_latex(v)}\\){_approximation([v])}" for v in values], ""]


def format_compound(plan: PlanOutcome) -> str:
    """複合題的回答：結論、最終答案、每一步的計算（全部由計算引擎完成，附理由）、沒有根據的答案提醒。"""
    lines: list[str] = []
    if plan.status is PlanStatus.FINISHED:
        lines += [f"**結論**：{plan.answer_text}", ""]
        lines += _final_answer_lines(plan.final_values)
    else:
        lines += [f"**沒有完成**：{plan.message}", ""]
    computed = [step for step in plan.steps if step.result is not None]
    done = {step.index: step.result for step in computed}
    if computed:
        lines.append("**計算過程**（每一步都由計算引擎完成）")
        for number, step in enumerate(computed, start=1):
            reason = readable_text(str(step.request.get("thought", "")), done)
            lines.append(_compound_step_line(number, step.result, reason))
        lines.append("")
    if plan.ungrounded_values:
        values = "、".join(plan.ungrounded_values)
        lines.append(f"⚠️ 以下答案沒有對應的計算結果，請自行核對：{values}")
    return "\n".join(lines).strip()


def format_ask(expr: sp.Basic | None) -> str:
    """看不出要做什麼：有式子時顯示式子並列出常見的運算；沒有式子時請學生附上題目。"""
    if expr is None:
        return "\n".join([
            "我不確定要對這題做什麼，要對它做什麼呢？",
            "",
            "請把題目（式子）和要做的事一起寫清楚，例如「求 x² sin x 的導數」或「計算 ∫₀¹ x eˣ dx」。",
        ])
    shown = to_latex(expr)
    if isinstance(expr, sp.Rel):
        options = ["解方程式（求 x 的值）", "隱函數微分（求 dy/dx）", "求導數、求積分（請說明是對哪一邊）"]
    else:
        options = ["求導數（幾階）", "求積分（不定積分，或給上下限）", "化簡、展開或因式分解", "求極限（x 趨近多少）", "代入某個值求數值"]
    lines = [f"這是一個式子：\\({shown}\\)", "", "要對它做什麼呢？例如：", *[f"- {o}" for o in options]]
    lines += ["", f"請把要做的事和式子一起再問一次，例如「求 \\({shown}\\) 的導數」。"]
    return "\n".join(lines)
