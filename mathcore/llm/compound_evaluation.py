"""用複合題題集評估多步驟解題（LLM 規劃 + Engine 計算）。

    python -m mathcore.llm.compound_evaluation --think

評分：狀態為完成、final_values 包含所有標準答案、而且每個 final_value 都有根據
（等於某一步 Engine 算出的值，不是 LLM 自己算的）。
"""

import argparse
import json
import time
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path

from mathcore.golden import equivalent
from mathcore.llm.client import ChatClient, OllamaClient
from mathcore.llm.evaluation import REPORT_DIR
from mathcore.llm.planner import PlanOutcome, PlanStatus, solve_compound

DEFAULT_DATASET = Path(__file__).resolve().parents[2] / "tests" / "data" / "problems_compound.json"


@dataclass(frozen=True)
class CompoundReport:
    id: str
    question: str
    passed: bool
    status: str
    values_ok: bool
    grounded: bool
    missing_values: tuple[str, ...]
    final_values: tuple[str, ...]
    ungrounded_values: tuple[str, ...]
    steps: int
    failed_steps: int
    answer_text: str
    plan: tuple[str, ...]
    seconds: float


def grade(problem: dict, outcome: PlanOutcome, seconds: float = 0.0) -> CompoundReport:
    """評分一題複合題。"""
    expected = problem["expected_values"]
    missing = tuple(v for v in expected if not any(equivalent(v, got) for got in outcome.final_values))
    finished = outcome.status is PlanStatus.FINISHED
    plan = tuple(
        f"{s.request.get('operation')}: {s.request.get('expression')}" + ("" if s.error is None else f"  ✗ {s.error}")
        for s in outcome.steps
    )
    return CompoundReport(
        id=problem["id"],
        question=problem["question"],
        passed=finished and not missing and outcome.grounded,
        status=outcome.status.value,
        values_ok=finished and not missing,
        grounded=outcome.grounded,
        missing_values=missing,
        final_values=outcome.final_values,
        ungrounded_values=outcome.ungrounded_values,
        steps=len(outcome.steps),
        failed_steps=sum(s.error is not None for s in outcome.steps),
        answer_text=outcome.answer_text or outcome.message,
        plan=plan,
        seconds=round(seconds, 1),
    )


def run(client: ChatClient, problems: list[dict]) -> list[CompoundReport]:
    reports = []
    for problem in problems:
        start = time.perf_counter()
        outcome = solve_compound(problem["question"], client)
        reports.append(grade(problem, outcome, time.perf_counter() - start))
        print(f"{problem['id']} {'✅' if reports[-1].passed else '❌'} {reports[-1].seconds}s", flush=True)
    return reports


def render_markdown(reports: list[CompoundReport], label: str = "") -> str:
    passed = sum(r.passed for r in reports)
    lines = [
        f"# 複合題評估{f'（{label}）' if label else ''}",
        "",
        f"- 通過：**{passed} / {len(reports)}**",
        f"- 答案正確：{sum(r.values_ok for r in reports)} / {len(reports)}",
        f"- 答案都有根據（來自 Engine）：{sum(r.grounded for r in reports)} / {len(reports)}",
        f"- 平均 {sum(r.steps for r in reports) / len(reports):.1f} 步、{sum(r.seconds for r in reports) / len(reports):.0f} 秒",
        "",
        "| 題號 | 結果 | 步數（失敗） | 最終答案 | 問題 |",
        "|---|---|---|---|---|",
    ]
    for r in reports:
        problems = []
        if r.status != "finished":
            problems.append(f"狀態 {r.status}")
        if r.missing_values:
            problems.append(f"缺少 {', '.join(r.missing_values)}")
        if r.ungrounded_values:
            problems.append(f"沒有根據：{', '.join(r.ungrounded_values)}")
        values = ", ".join(r.final_values).replace("|", "\\|")
        lines.append(f"| {r.id} | {'✅' if r.passed else '❌'} | {r.steps}（{r.failed_steps}） | {values} | {'；'.join(problems)} |")
    lines += ["", "## 各題步驟", ""]
    for r in reports:
        lines.append(f"### {r.id}：{r.question}")
        lines += [f"{i}. {step}" for i, step in enumerate(r.plan, start=1)]
        lines += ["", f"> {r.answer_text}", ""]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="評估複合題的多步驟解題")
    parser.add_argument("--think", action="store_true", help="開啟模型的思考模式")
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    args = parser.parse_args()
    client = OllamaClient(think=args.think)
    problems = json.loads(args.dataset.read_text(encoding="utf-8"))["problems"]
    reports = run(client, problems)
    label = f"{client.model}{'，思考模式' if args.think else ''}"
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    base = REPORT_DIR / f"compound-eval-{datetime.now().strftime('%Y%m%d-%H%M%S')}"
    base.with_suffix(".json").write_text(json.dumps([asdict(r) for r in reports], ensure_ascii=False, indent=2), encoding="utf-8")
    base.with_suffix(".md").write_text(render_markdown(reports, label), encoding="utf-8")
    print(render_markdown(reports, label))
    print(f"報告已存到 {base.with_suffix('.md')}")


if __name__ == "__main__":
    main()
