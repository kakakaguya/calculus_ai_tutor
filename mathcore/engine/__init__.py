"""Engine 對外的 API。每次呼叫都在沙箱子程序中執行，一律回傳 EngineResult，不會拋出例外。

使用範例：
    differentiate("e^(x^2) sin(x)", "x", order=2)      # 二階導數
    integrate("x^2", "x", lower="0", upper="1")         # 定積分
    execute(parsed_problem)                              # 執行 LLM 解析出的題目

所有函式共同的關鍵字參數：
    functions：自訂函數名稱，例如 ["y"] 讓 y(x) 被當成未知函數
    timeout：整次呼叫的總時間上限（秒）；不填時為計算 10 秒 + 產生步驟 3 秒 + 驗證 5 秒
    verify：是否在計算後自動驗證結果（預設開啟），結果放在 EngineResult.verification
"""

import inspect
from typing import Any

from mathcore.engine.runner import run_isolated
from mathcore.engine.worker import OPERATIONS, failure
from mathcore.schema import EngineResult, ErrorInfo, ErrorType, Operation, ParsedProblem

Functions = tuple[str, ...] | list[str]


def _run(operation: Operation, timeout: float | None, verify: bool, **arguments: Any) -> EngineResult:
    """把運算名稱與參數交給沙箱執行。"""
    return run_isolated(operation, arguments, timeout, verify)


def differentiate(expression: str, variable: str | None = None, order: int = 1, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """微分：對 y = f(x) 這類函數求 order 階導數（多變數時為偏導數；函數可含上下限有 x 的積分，用微積分基本定理）。"""
    return _run(Operation.DIFFERENTIATE, timeout, verify, expression=expression, variable=variable, order=order, functions=functions)


def implicit_differentiate(expression: str, variable: str | None = None, dependent: str = "y", order: int = 1, point: dict[str, Any] | None = None, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """隱函數微分：由方程式（例如 x² + y² = 25）求 dy/dx 或 d²y/dx²，y 是 x 的函數；可指定點求該點的值（切線斜率）。"""
    return _run(Operation.IMPLICIT_DIFFERENTIATE, timeout, verify, expression=expression, variable=variable, dependent=dependent, order=order, point=point, functions=functions)


def gradient(expression: str, variables: list[str] | None = None, point: dict[str, Any] | None = None, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """梯度：題目要求「梯度」或 ∇f 時使用（回傳所有偏導數組成的向量）；只求單一偏導數請用 differentiate。"""
    return _run(Operation.GRADIENT, timeout, verify, expression=expression, variables=variables, point=point, functions=functions)


def directional_derivative(expression: str, vector: list[Any], variables: list[str] | None = None, point: dict[str, Any] | None = None, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """方向導數：沿著向量 v 方向的 D_u f = ∇f · u（會同時算出梯度與單位向量），可指定點。"""
    return _run(Operation.DIRECTIONAL_DERIVATIVE, timeout, verify, expression=expression, vector=vector, variables=variables, point=point, functions=functions)


def integrate(expression: str, variable: str | None = None, lower: Any = None, upper: Any = None, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """積分：不填上下限為不定積分，填上下限為定積分（可用 "oo" 表示無窮，即瑕積分）。"""
    return _run(Operation.INTEGRATE, timeout, verify, expression=expression, variable=variable, lower=lower, upper=upper, functions=functions)


def limit(expression: str, variable: str | None = None, point: Any = "0", direction: str | None = None, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """極限：variable 趨近 point；direction 為 "+"（右極限）、"-"（左極限），不填為雙側極限。"""
    return _run(Operation.LIMIT, timeout, verify, expression=expression, variable=variable, point=point, direction=direction, functions=functions)


def series(expression: str, variable: str | None = None, point: Any = "0", order: int = 6, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """級數展開：在 point 附近展開到 order 階（泰勒／麥克勞林級數）。"""
    return _run(Operation.SERIES, timeout, verify, expression=expression, variable=variable, point=point, order=order, functions=functions)


def simplify(expression: str, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """化簡運算式。"""
    return _run(Operation.SIMPLIFY, timeout, verify, expression=expression, functions=functions)


def expand(expression: str, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """展開運算式。"""
    return _run(Operation.EXPAND, timeout, verify, expression=expression, functions=functions)


def factor(expression: str, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """因式分解。"""
    return _run(Operation.FACTOR, timeout, verify, expression=expression, functions=functions)


def solve(expression: str | list[str], variables: str | list[str] | None = None, conditions: Functions = (), *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """解方程式、不等式或聯立方程式（傳入列表）；conditions 為題目限制條件，例如 ["x > 0"]。"""
    return _run(Operation.SOLVE, timeout, verify, expression=expression, variables=variables, conditions=conditions, functions=functions)


def substitute(expression: str, substitutions: dict[str, Any], *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """代入：把變數換成指定的值或式子，例如 {"x": "2"}，結果仍為符號式子。"""
    return _run(Operation.SUBSTITUTE, timeout, verify, expression=expression, substitutions=substitutions, functions=functions)


def evaluate(expression: str, substitutions: dict[str, Any] | None = None, precision: int = 15, *, functions: Functions = (), timeout: float | None = None, verify: bool = True) -> EngineResult:
    """數值計算：代入數值後算出 precision 位有效數字的近似值。"""
    return _run(Operation.EVALUATE, timeout, verify, expression=expression, substitutions=substitutions, precision=precision, functions=functions)


# 這些運算的變數取自 ParsedProblem.variables 的第一個
_MULTI_VARIABLE = {Operation.GRADIENT, Operation.DIRECTIONAL_DERIVATIVE}
_SINGLE_VARIABLE = {Operation.DIFFERENTIATE, Operation.IMPLICIT_DIFFERENTIATE, Operation.INTEGRATE, Operation.LIMIT, Operation.SERIES}


def _problem_arguments(problem: ParsedProblem) -> dict[str, Any]:
    """把 ParsedProblem 轉成對應運算的參數。

    parameters 直接展開成參數（例如 {"order": 2}）；
    微積分運算取第一個變數，解方程式則傳入全部變數與題目條件。
    """
    arguments: dict[str, Any] = {"expression": problem.expression, **problem.parameters}
    if problem.operation in _SINGLE_VARIABLE and problem.variables:
        arguments["variable"] = problem.variables[0]
    if problem.operation in _MULTI_VARIABLE:
        arguments["variables"] = list(problem.variables) or None
    if problem.operation is Operation.IMPLICIT_DIFFERENTIATE and len(problem.variables) > 1:
        arguments.setdefault("dependent", problem.variables[1])  # variables = [自變數, 應變數]
    if problem.operation is Operation.SOLVE:
        # 聯立方程式以「;」分隔，例如 "x + y = 3; x - y = 1"
        equations = [part.strip() for part in problem.expression.split(";") if part.strip()]
        arguments["expression"] = equations if len(equations) > 1 else problem.expression
        arguments["variables"] = list(problem.variables) or None
        arguments["conditions"] = list(problem.conditions)
    return arguments


def execute(problem: ParsedProblem, timeout: float | None = None, verify: bool = True) -> EngineResult:
    """執行一個 ParsedProblem（來自 MathParser 或 LLM 的解析結果）。

    執行前先檢查參數名稱：若有該運算不接受的參數（例如 LLM 自創的欄位）或缺少必填參數，
    直接回報 INVALID_ARGUMENT，不進入計算。
    """
    arguments = _problem_arguments(problem)
    signature = inspect.signature(OPERATIONS[problem.operation]).parameters
    unknown = sorted(set(arguments) - set(signature))
    missing = [name for name, p in signature.items() if p.default is inspect.Parameter.empty and name not in arguments]
    if unknown:
        message = f"{problem.operation.value} 不接受參數：{', '.join(unknown)}（可用：{', '.join(sorted(signature))}）"
        return failure(problem.operation, arguments, ErrorInfo(error_type=ErrorType.INVALID_ARGUMENT, message=message))
    if missing:
        message = f"{problem.operation.value} 缺少必填參數：{', '.join(missing)}"
        return failure(problem.operation, arguments, ErrorInfo(error_type=ErrorType.INVALID_ARGUMENT, message=message))
    return run_isolated(problem.operation, arguments, timeout, verify)
