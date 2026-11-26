"""LLM 整合：用本機模型（Ollama + Qwen3）把題目解析成 ParsedProblem。

    from mathcore.llm import OllamaClient, parse_problem
    outcome = parse_problem("求 x³ sin x 的導數", OllamaClient())
"""

from mathcore.llm.client import ChatClient, OllamaClient
from mathcore.llm.parser import ParseOutcome, ParseStatus, parse_problem

__all__ = ["ChatClient", "OllamaClient", "ParseOutcome", "ParseStatus", "parse_problem"]
