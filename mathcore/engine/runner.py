"""把一次 Engine 運算交給沙箱執行，並把沙箱層級的失敗（逾時、異常結束）轉成 EngineResult。"""

from typing import Any

from mathcore.engine.worker import failure, run
from mathcore.sandbox import DEFAULT_TIMEOUT_SECONDS, SandboxFailure, run_in_sandbox
from mathcore.schema import EngineResult, ErrorInfo, Operation
from mathcore.verifier.budget import DEFAULT_STEPS_SECONDS, DEFAULT_VERIFY_SECONDS


def run_isolated(
    operation: Operation,
    arguments: dict[str, Any],
    timeout: float | None = None,
    verify: bool = True,
) -> EngineResult:
    """在子程序中執行運算（含驗證）。

    timeout：整次呼叫（計算 + 產生步驟 + 驗證）的總時間上限。
    不指定時使用預設值：計算 10 秒，再加上產生步驟與驗證各自的時間上限，
    這樣步驟或驗證跑太久只會讓它們被省略，不會連計算結果一起遺失。
    """
    default_total = DEFAULT_TIMEOUT_SECONDS + DEFAULT_STEPS_SECONDS + (DEFAULT_VERIFY_SECONDS if verify else 0)
    total_seconds = default_total if timeout is None else timeout
    payload = run_in_sandbox(run, (operation, arguments, verify), total_seconds)
    if isinstance(payload, SandboxFailure):
        error = ErrorInfo(error_type=payload.error_type, message=payload.message)
        return failure(operation, arguments, error)
    return EngineResult.model_validate(payload)
