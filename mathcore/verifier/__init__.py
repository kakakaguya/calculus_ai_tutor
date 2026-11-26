"""Verifier 對外 API：檢查計算結果是否正確。

Engine 每次計算成功都會自動附上驗證結果（EngineResult.verification）；
這裡另外提供兩個函式，用來驗證「不是 Engine 算出來的」答案，例如 LLM 或學生給的答案：

    verify(engine_result)                      # 驗證一個 EngineResult（可自行建立）
    verify_equivalence("2sin(x)cos(x)", "sin(2x)")   # 兩個式子是否等價

兩者都在沙箱子程序中執行，一律回傳 VerificationResult，不會拋出例外。
"""

from mathcore.sandbox import SandboxFailure, run_in_sandbox
from mathcore.schema import EngineResult, VerificationResult, VerificationStatus
from mathcore.verifier.budget import DEFAULT_VERIFY_SECONDS

_SANDBOX_GRACE_SECONDS = 2.0  # 子程序啟動與回傳結果的額外時間


def _unable(message: str) -> VerificationResult:
    return VerificationResult(status=VerificationStatus.UNABLE_TO_VERIFY, method="none", details=message)


def _from_payload(payload: dict | SandboxFailure) -> VerificationResult:
    """把沙箱回傳的資料轉回 VerificationResult；沙箱失敗（逾時等）視為無法驗證。"""
    if isinstance(payload, SandboxFailure):
        return _unable(f"驗證未完成：{payload.message}")
    return VerificationResult.model_validate(payload)


def verify(result: EngineResult, timeout: float | None = None) -> VerificationResult:
    """驗證一個 EngineResult 的答案是否正確（依 result.arguments 重建原題目）。

    計算失敗或沒有結果時回傳 UNABLE_TO_VERIFY。
    """
    if not result.success or result.result is None:
        return _unable("計算沒有成功，沒有可驗證的結果")
    from mathcore.verifier import from_text

    limit = timeout if timeout is not None else DEFAULT_VERIFY_SECONDS + _SANDBOX_GRACE_SECONDS
    return _from_payload(run_in_sandbox(from_text.run, (result.model_dump(mode="json"),), limit))


def verify_equivalence(
    expression_a: str,
    expression_b: str,
    *,
    conditions: tuple[str, ...] | list[str] = (),
    functions: tuple[str, ...] | list[str] = (),
    timeout: float | None = None,
) -> VerificationResult:
    """檢查兩個式子是否等價（例如學生答案與標準答案）。

    conditions：變數的限制條件，例如 ["x > 0"]，數值檢查只在符合條件的點上取樣
    functions：自訂函數名稱
    """
    from mathcore.verifier import from_text

    limit = timeout if timeout is not None else DEFAULT_VERIFY_SECONDS + _SANDBOX_GRACE_SECONDS
    arguments = (expression_a, expression_b, list(conditions), list(functions))
    return _from_payload(run_in_sandbox(from_text.run_equivalence, arguments, limit))
