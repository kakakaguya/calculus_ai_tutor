"""通用沙箱：在獨立子程序中執行一個工作，並限制執行時間與記憶體（Engine 與 Verifier 共用）。

SymPy 遇到某些積分、方程式或化簡可能跑好幾分鐘甚至不會結束，
而在 Python 中，只有「另一個程序」才能從外部被強制停止，因此計算一律放進子程序。
"""

import multiprocessing as mp
import os
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from multiprocessing.connection import Connection
from typing import Any

from mathcore.schema import ErrorType

# 時間與記憶體上限可用環境變數調整
DEFAULT_TIMEOUT_SECONDS = float(os.environ.get("MATHCORE_TIMEOUT_SECONDS", "10"))
MEMORY_LIMIT_BYTES = int(os.environ.get("MATHCORE_MEMORY_LIMIT_BYTES", str(2 * 1024**3)))
_JOIN_SECONDS = 1.0  # 停止子程序後，最多等待它結束的秒數
# forkserver 預先載入的模組：之後每個子程序都不必重新 import SymPy
_PRELOAD = ["mathcore.engine.worker", "mathcore.verifier.from_text"]

Task = Callable[..., dict[str, Any]]


@dataclass(frozen=True)
class SandboxFailure:
    """子程序沒有正常回傳結果（逾時或異常結束）。"""

    error_type: ErrorType
    message: str


@lru_cache(maxsize=1)
def _context() -> mp.context.BaseContext:
    """選擇建立子程序的方式（只決定一次）。

    優先使用 forkserver：SymPy 只在伺服程序載入一次，之後每次建立子程序都很快，
    而且在多執行緒的網頁伺服器中也安全。Windows 沒有 forkserver，改用 spawn。
    """
    if "forkserver" in mp.get_all_start_methods():
        context = mp.get_context("forkserver")
        context.set_forkserver_preload(_PRELOAD)
        return context
    return mp.get_context("spawn")


def _limit_memory() -> None:
    """限制子程序可使用的記憶體上限（Linux／macOS）；Windows 沒有此功能，只靠時間上限保護。"""
    try:
        import resource
    except ImportError:
        return
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))


def _child(task: Task, arguments: tuple[Any, ...], connection: Connection) -> None:
    """子程序的進入點：設定記憶體上限 → 執行工作 → 把結果送回主程序。"""
    _limit_memory()
    connection.send(task(*arguments))
    connection.close()


def run_in_sandbox(task: Task, arguments: tuple[Any, ...], timeout: float | None = None) -> dict[str, Any] | SandboxFailure:
    """在子程序中執行 task(*arguments)，最多等待 timeout 秒（預設 10 秒）。

    task 必須是模組層級的函式（子程序要能依名稱找到它），並回傳可序列化的 dict。
    - 時間內收到結果 → 回傳該 dict
    - 逾時 → 強制停止子程序，回傳 SandboxFailure(TIMEOUT)
    - 子程序異常結束（例如超出記憶體）→ 回傳 SandboxFailure(COMPUTATION_ERROR)
    不論哪種情況，結束前都會確保子程序已被停止並回收。
    """
    limit = DEFAULT_TIMEOUT_SECONDS if timeout is None else timeout
    context = _context()
    receiver, sender = context.Pipe(duplex=False)
    process = context.Process(target=_child, args=(task, arguments, sender), daemon=True)
    process.start()
    sender.close()  # 主程序只負責接收；關掉傳送端，子程序結束時接收端才會收到 EOF
    try:
        if not receiver.poll(limit):
            return SandboxFailure(ErrorType.TIMEOUT, f"計算超過 {limit:g} 秒，已中止")
        return receiver.recv()
    except EOFError:
        return SandboxFailure(ErrorType.COMPUTATION_ERROR, "計算程序異常結束（可能超出記憶體限制）")
    finally:
        if process.is_alive():
            process.kill()
        process.join(_JOIN_SECONDS)
        receiver.close()
