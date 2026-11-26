"""在沙箱子程序內執行單一運算，並把所有結果轉成統一格式。

這裡不讓任何例外往外傳：解析錯誤、可預期的失敗、SymPy 內部崩潰，
全部轉成帶有錯誤類型的 EngineResult（以 dict 形式透過 Pipe 傳回主程序）。
"""

from collections.abc import Callable
from typing import Any

import sympy as sp

from mathcore.engine import algebra, calculus, implicit, multivariable
from mathcore.engine.common import EngineFailure, Outcome, to_text
from mathcore.printing import to_latex
from mathcore.parsing import ExpressionParseError
from mathcore.schema import EngineResult, ErrorInfo, ErrorType, Operation, VerificationResult
from mathcore.verifier.budget import call_with_time_limit, run_with_budget

MAX_EXACT_LENGTH = 300  # 數值結果的精確式超過這個字數，就改顯示近似值
APPROXIMATION_DIGITS = 15
APPROXIMATION_SECONDS = 3
_APPROXIMATED = "精確答案是很長的式子（{length} 字，含特殊函數或很大的數），這裡只列出 {digits} 位有效數字的近似值"
_SPECIAL_FUNCTION_NOTE = "結果含特殊函數"  # 改成近似值後，「特殊函數是正確的表示法」這句提醒就不適用了

# 運算名稱 → 實際執行的函式
OPERATIONS: dict[Operation, Callable[..., Outcome]] = {
    Operation.DIFFERENTIATE: calculus.differentiate,
    Operation.IMPLICIT_DIFFERENTIATE: implicit.implicit_differentiate,
    Operation.GRADIENT: multivariable.gradient,
    Operation.DIRECTIONAL_DERIVATIVE: multivariable.directional_derivative,
    Operation.INTEGRATE: calculus.integrate,
    Operation.LIMIT: calculus.limit,
    Operation.SERIES: calculus.series,
    Operation.SIMPLIFY: algebra.simplify,
    Operation.EXPAND: algebra.expand,
    Operation.FACTOR: algebra.factor,
    Operation.SOLVE: algebra.solve,
    Operation.SUBSTITUTE: algebra.substitute,
    Operation.EVALUATE: algebra.evaluate,
}


def expression_label(arguments: dict[str, Any]) -> str:
    """取得原始運算式文字，放進結果的 expression 欄位；聯立方程式以「; 」連接。"""
    expression = arguments.get("expression", "")
    return "; ".join(map(str, expression)) if isinstance(expression, list) else str(expression)


def failure(operation: Operation, arguments: dict[str, Any], error: ErrorInfo, **extra: Any) -> EngineResult:
    """建立一個失敗的 EngineResult（success=False，附上錯誤資訊與原始參數）。"""
    return EngineResult(
        success=False,
        operation=operation,
        expression=expression_label(arguments),
        error=error,
        arguments=arguments,
        **extra,
    )


def _from_engine_failure(operation: Operation, arguments: dict[str, Any], exc: EngineFailure) -> EngineResult:
    """把可預期的失敗（EngineFailure）轉成 EngineResult，保留未計算完的結果與 details。"""
    error = ErrorInfo(error_type=exc.error_type, message=exc.message, fallback=exc.fallback)
    result = None if exc.result is None else to_text(exc.result)
    return failure(operation, arguments, error, result=result, details=exc.details)


def _verification(outcome: Outcome, verify: bool) -> VerificationResult | None:
    """在時間上限內執行這個結果的驗證；關閉驗證或沒有對應驗證方法時回傳 None。"""
    if not verify or outcome.check is None:
        return None
    return run_with_budget(outcome.check)


def _approximation(value: sp.Expr) -> sp.Float | None:
    """高精度數值近似（例如 sin 的參數有上百位數時，一般浮點數會算錯）；算不出有限實數時回傳 None。"""
    approximate = call_with_time_limit(lambda: sp.N(value, APPROXIMATION_DIGITS, maxn=2000), APPROXIMATION_SECONDS)
    if isinstance(approximate, sp.Float) and approximate.is_finite:
        return approximate
    return None


def displayed(value: Any, details: dict[str, Any], warnings: tuple[str, ...]) -> tuple[Any, dict[str, Any], tuple[str, ...]]:
    """決定要顯示的結果：數值結果的精確式太長（例如上百位數的超幾何函數）時改用近似值。

    含變數的式子即使很長也保留精確式，因為式子本身就是答案。
    驗證仍然使用精確值（outcome.check 在計算時就綁定了精確值）。
    """
    text = to_text(value)
    # 不用 is_number：含超幾何函數 hyper 的常數，SymPy 會回報 is_number = False
    if len(text) <= MAX_EXACT_LENGTH or not isinstance(value, sp.Expr) or value.free_symbols:
        return value, details, warnings
    approximate = _approximation(value)
    if approximate is None:
        return value, details, warnings
    note = _APPROXIMATED.format(length=len(text), digits=APPROXIMATION_DIGITS)
    kept = tuple(w for w in warnings if not w.startswith(_SPECIAL_FUNCTION_NOTE))
    return approximate, {**details, "exact_form": text}, (*kept, note)


def _compute(operation: Operation, arguments: dict[str, Any], verify: bool) -> EngineResult:
    """執行運算、驗證結果，包裝成成功的 EngineResult（結果同時提供文字與 LaTeX 格式）。"""
    outcome = OPERATIONS[operation](**arguments)
    value, details, warnings = displayed(outcome.value, outcome.details, outcome.warnings)
    return EngineResult(
        success=True,
        operation=operation,
        expression=expression_label(arguments),
        result=to_text(value),
        latex=to_latex(value),
        warnings=warnings,
        details=details,
        verification=_verification(outcome, verify),
        arguments=arguments,
        steps=outcome.steps,
    )


def run(operation: Operation, arguments: dict[str, Any], verify: bool = True) -> dict[str, Any]:
    """沙箱的進入點：執行運算（verify 為 True 時一併驗證），並把各種例外對應到錯誤類型。

    - 運算式解析失敗 → 解析器給的錯誤類型（例如括號不成對）
    - EngineFailure → 該失敗指定的類型（例如極限不存在）
    - 除以零 → DIVISION_BY_ZERO
    - SymPy 不支援 → UNSUPPORTED_OPERATION
    - 記憶體或遞迴超限、其他任何錯誤 → COMPUTATION_ERROR
    回傳 dict（而非物件），才能透過 Pipe 傳回主程序。
    """
    try:
        result = _compute(operation, arguments, verify)
    except ExpressionParseError as exc:
        result = failure(operation, arguments, exc.error)
    except EngineFailure as exc:
        result = _from_engine_failure(operation, arguments, exc)
    except ZeroDivisionError:
        result = failure(operation, arguments, ErrorInfo(error_type=ErrorType.DIVISION_BY_ZERO, message="計算中出現除以零"))
    except NotImplementedError:
        error = ErrorInfo(error_type=ErrorType.UNSUPPORTED_OPERATION, message="SymPy 不支援這種計算")
        result = failure(operation, arguments, error)
    except (MemoryError, RecursionError):
        error = ErrorInfo(error_type=ErrorType.COMPUTATION_ERROR, message="計算過於複雜，超出資源限制")
        result = failure(operation, arguments, error)
    except Exception as exc:  # 其他 SymPy 錯誤一律轉成有類型的錯誤，不讓程式崩潰
        error = ErrorInfo(error_type=ErrorType.COMPUTATION_ERROR, message=f"計算失敗（{type(exc).__name__}）")
        result = failure(operation, arguments, error)
    return result.model_dump(mode="json")
