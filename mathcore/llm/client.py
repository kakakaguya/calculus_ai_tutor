"""LLM 連線。解析流程只依賴 ChatClient 介面，測試時可以換成假的 LLM。"""

import os
from typing import Any, Protocol

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "qwen3:8b")
DEFAULT_HOST = os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")
# 上下文長度上限：多輪對話會越來越長，限制它避免記憶體不足（本機 8B 模型很吃記憶體）
DEFAULT_NUM_CTX = int(os.environ.get("OLLAMA_NUM_CTX", "8192"))


class ChatClient(Protocol):
    """送出對話，要求模型依 schema（JSON Schema）輸出，回傳模型輸出的文字。"""

    def chat(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> str: ...


class TextClient(Protocol):
    """送出對話，回傳模型直接寫出的文字（不限制成 JSON）。

    要模型寫含 LaTeX 的說明文字時用這個：JSON 字串的反斜線後面只能接 " \\ / b f n r t u，
    結構化輸出會擋掉 \\sin 的 s，模型只好改寫成 \\tan（實測 3 次都如此）。
    """

    def complete(self, messages: list[dict[str, str]]) -> str: ...


class OllamaClient:
    """透過 Ollama 呼叫本機模型（預設 qwen3:8b）。

    使用結構化輸出（format=JSON Schema），模型只能輸出符合格式的 JSON；
    關閉 Qwen3 的思考模式並把 temperature 設為 0，讓解析結果穩定、快速。
    """

    def __init__(
        self,
        model: str = DEFAULT_MODEL,
        host: str = DEFAULT_HOST,
        temperature: float = 0.0,
        think: bool = False,
        num_ctx: int = DEFAULT_NUM_CTX,
    ) -> None:
        import ollama

        self.model = model
        self._client = ollama.Client(host=host)
        self._options = {"temperature": temperature, "num_ctx": num_ctx}
        self._think = think

    def chat(self, messages: list[dict[str, str]], schema: dict[str, Any]) -> str:
        reply = self._client.chat(model=self.model, messages=messages, format=schema, think=self._think, options=self._options)
        return reply["message"]["content"]

    def complete(self, messages: list[dict[str, str]]) -> str:
        reply = self._client.chat(model=self.model, messages=messages, think=self._think, options=self._options)
        return reply["message"]["content"]
