"""用測試題集評估 LLM 解析的準確率。

    python -m mathcore.llm.evaluation              # 用 Ollama 跑全部題目，報告存到 data/quality_runs/

每題的評分：
- 需要確認的題目：LLM 必須回報 needs_clarification
- 其他題目：運算要選對，而且用 LLM 的解析結果計算出的答案要和手算答案一致
  （參數是否與標準解析相同另外記錄，用來找出錯誤原因；答案對但寫法不同不扣分）
"""

import argparse
import inspect
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from mathcore.engine import execute
from mathcore.engine.worker import OPERATIONS
from mathcore.golden import GoldenProblem, check_answer, load_golden
from mathcore.llm.client import ChatClient, OllamaClient
from mathcore.llm.parser import ParseOutcome, ParseStatus, parse_problem
from mathcore.parsing import ExpressionParseError, parse_expression
from mathcore.schema import Operation

REPORT_DIR = Path(__file__).resolve().parents[2] / "data" / "quality_runs"


@dataclass(frozen=True)
class ProblemReport:
    id: str
    question: str
    passed: bool
    status: str
    operation_ok: bool | None = None
    parameters_ok: bool | None = None
    answer_ok: bool | None = None
    notes: tuple[str, ...] = ()
    parsed: dict[str, Any] | None = None
    seconds: float = 0.0


def _same_value(a: Any, b: Any) -> bool:
    """參數值是否相同：數字直接比，式子（"pi/2" 與 "π/2"）用解析器比較。"""
    if a == b:
        return True
    try:
        return parse_expression(str(a)).expr == parse_expression(str(b)).expr
    except ExpressionParseError:
        return False


def _parameter_notes(problem: GoldenProblem, outcome: ParseOutcome) -> list[str]:
    """與標準解析比較參數；未填的參數視為使用預設值。"""
    expected = problem.expected_parse or {}
    operation = Operation(expected["operation"])
    defaults = {
        name: p.default for name, p in inspect.signature(OPERATIONS[operation]).parameters.items()
        if p.default is not inspect.Parameter.empty
    }
    actual = dict(outcome.problem.parameters)
    notes = []
    for name, want in (expected.get("parameters") or {}).items():
        got = actual.get(name, defaults.get(name))
        accepted = problem.accept.get(f"parameters.{name}", [want])
        if not any(_same_value(got, option) for option in accepted):
            notes.append(f"參數 {name}：應為 {want}，實際為 {got}")
    return notes


def _grade_runnable(problem: GoldenProblem, outcome: ParseOutcome) -> tuple[bool, dict[str, Any], list[str]]:
    if outcome.status is not ParseStatus.OK:
        detail = "；".join(outcome.questions) or outcome.message
        return False, {}, [f"解析狀態為 {outcome.status.value}（{detail}）"]
    expected_operation = problem.expected_parse["operation"]
    operation_ok = outcome.problem.operation.value == expected_operation
    notes = [] if operation_ok else [f"運算應為 {expected_operation}，實際為 {outcome.problem.operation.value}"]
    parameter_notes = _parameter_notes(problem, outcome) if operation_ok else []
    answer_ok, reason = check_answer(problem, execute(outcome.problem, verify=False))
    if not answer_ok:
        notes.append(f"答案錯誤：{reason}")
    flags = {"operation_ok": operation_ok, "parameters_ok": not parameter_notes, "answer_ok": answer_ok}
    return operation_ok and answer_ok, flags, notes + parameter_notes


def grade(problem: GoldenProblem, outcome: ParseOutcome, seconds: float = 0.0) -> ProblemReport:
    """評分一題。"""
    parsed = outcome.problem.model_dump(mode="json", exclude_defaults=True) if outcome.problem else None
    common = {"id": problem.id, "question": problem.question, "status": outcome.status.value, "parsed": parsed, "seconds": round(seconds, 2)}
    if problem.expected["kind"] == "clarify":
        passed = outcome.status is ParseStatus.NEEDS_CLARIFICATION
        notes = () if passed else (f"應向學生確認：{problem.expected['reason']}",)
        return ProblemReport(passed=passed, notes=notes, **common)
    passed, flags, notes = _grade_runnable(problem, outcome)
    return ProblemReport(passed=passed, notes=tuple(notes), **flags, **common)


def run_evaluation(client: ChatClient, problems: tuple[GoldenProblem, ...] | None = None) -> list[ProblemReport]:
    """逐題解析並評分。"""
    reports = []
    for problem in problems or load_golden():
        start = time.perf_counter()
        outcome = parse_problem(problem.question, client)
        reports.append(grade(problem, outcome, time.perf_counter() - start))
    return reports


def render_markdown(reports: list[ProblemReport], model: str = "") -> str:
    """把評估結果整理成 Markdown 報告。"""
    passed = sum(r.passed for r in reports)
    runnable = [r for r in reports if r.operation_ok is not None]
    lines = [
        f"# LLM 解析評估{f'（{model}）' if model else ''}",
        "",
        f"- 通過：**{passed} / {len(reports)}**（{passed / len(reports):.0%}）",
        f"- 運算選對：{sum(bool(r.operation_ok) for r in runnable)} / {len(runnable)}",
        f"- 答案正確：{sum(bool(r.answer_ok) for r in runnable)} / {len(runnable)}",
        f"- 平均每題 {sum(r.seconds for r in reports) / len(reports):.1f} 秒",
        "",
        "| 題號 | 結果 | 狀態 | 題目 | 說明 |",
        "|---|---|---|---|---|",
    ]
    for r in reports:
        mark = "✅" if r.passed else "❌"
        question = r.question.replace("|", "\\|")
        notes = "；".join(r.notes).replace("|", "\\|")
        lines.append(f"| {r.id} | {mark} | {r.status} | {question} | {notes} |")
    return "\n".join(lines) + "\n"


def save_reports(reports: list[ProblemReport], model: str, directory: Path = REPORT_DIR) -> Path:
    """存成 JSON（完整資料）與 Markdown（摘要），回傳 Markdown 路徑。"""
    directory.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    base = directory / f"parser-eval-{stamp}"
    base.with_suffix(".json").write_text(
        json.dumps({"model": model, "reports": [asdict(r) for r in reports]}, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    markdown = base.with_suffix(".md")
    markdown.write_text(render_markdown(reports, model), encoding="utf-8")
    return markdown


def main() -> None:
    parser = argparse.ArgumentParser(description="用測試題集評估 LLM 解析準確率")
    parser.add_argument("--model", default=None, help="Ollama 模型名稱（預設 OLLAMA_MODEL 或 qwen3:8b）")
    parser.add_argument("--dataset", type=Path, default=None, help="題集 JSON 路徑（預設 tests/data/problems.json）")
    parser.add_argument("--think", action="store_true", help="開啟模型的思考模式（較慢，可能較準）")
    args = parser.parse_args()
    client = OllamaClient(think=args.think, **({"model": args.model} if args.model else {}))
    problems = load_golden(args.dataset) if args.dataset else None
    reports = run_evaluation(client, problems)
    label = f"{client.model}{'，思考模式' if args.think else ''}"
    path = save_reports(reports, label)
    print(render_markdown(reports, label))
    print(f"報告已存到 {path}")


if __name__ == "__main__":
    main()
