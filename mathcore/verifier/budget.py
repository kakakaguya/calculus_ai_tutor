"""限制單次驗證的執行時間，避免驗證本身（例如 simplify）卡住整個計算。

使用 SIGALRM 計時器（Linux／macOS 的主執行緒才有）；在不支援的環境下不設時間上限，
此時仍有外層沙箱的總時間上限保護。
"""

import os
import signal
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TypeVar

from mathcore.schema import VerificationResult, VerificationStatus

DEFAULT_VERIFY_SECONDS = float(os.environ.get("MATHCORE_VERIFY_SECONDS", "5"))
DEFAULT_STEPS_SECONDS = float(os.environ.get("MATHCORE_STEPS_SECONDS", "3"))

T = TypeVar("T")


class VerificationTimeout(BaseException):
    """驗證超時。繼承 BaseException，避免被檢查程式中的 `except Exception` 吞掉。"""


def _on_alarm(signum: int, frame: object) -> None:
    raise VerificationTimeout


@contextmanager
def _alarm(seconds: float) -> Iterator[None]:
    """在 seconds 秒後拋出 VerificationTimeout；離開時一定會取消計時器。"""
    try:
        previous = signal.signal(signal.SIGALRM, _on_alarm)
    except (AttributeError, ValueError):  # Windows 沒有 SIGALRM；非主執行緒不能設定訊號
        yield
        return
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, previous)


def call_with_time_limit(function: Callable[[], T], seconds: float) -> T | None:
    """在時間上限內執行「非必要」的工作（例如產生解題步驟）。

    超時或出錯時回傳 None，由呼叫端決定如何提示（例如加上「無法產生步驟」的警告）；
    這類工作失敗不應影響計算結果本身。
    """
    try:
        with _alarm(seconds):
            return function()
    except VerificationTimeout:
        return None
    except Exception:  # 非必要工作：失敗時回傳 None，呼叫端會加上警告
        return None


def run_with_budget(check: Callable[[], VerificationResult], seconds: float = DEFAULT_VERIFY_SECONDS) -> VerificationResult:
    """在時間上限內執行一個驗證；超時或驗證程式本身出錯時，回傳 UNABLE_TO_VERIFY（不讓錯誤往外傳）。"""
    try:
        with _alarm(seconds):
            return check()
    except VerificationTimeout:
        return VerificationResult(
            status=VerificationStatus.UNABLE_TO_VERIFY,
            method="timeout",
            details="驗證未完成",
            warnings=(f"驗證超過時間上限（{seconds:g} 秒），未完成",),
        )
    except Exception as exc:  # 驗證失敗不應影響計算結果本身
        return VerificationResult(
            status=VerificationStatus.UNABLE_TO_VERIFY,
            method="error",
            details="驗證未完成",
            warnings=(f"驗證過程發生錯誤（{type(exc).__name__}）",),
        )
