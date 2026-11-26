"""分流評估：計算引擎模式是否把題目送到對的地方（計算、只用課本講解、問學生要做什麼）。

    python -m tutor.routing_evaluation                    # 用 tests/data/routing.json
    python -m tutor.routing_evaluation --dataset 檔案.json
"""

import argparse
import json
import time
from pathlib import Path

from tutor.engine_tutor import AnswerKind, EngineAnswer, answer

DEFAULT_DATASET = Path(__file__).resolve().parents[1] / "tests" / "data" / "routing.json"
ASK_MARKER = "要對它做什麼"  # 「問學生要做什麼」回覆中的固定句子


def route_of(reply: EngineAnswer) -> str:
    """回覆實際走的路線：textbook（交給教材講解）、ask（問要做什麼）、compute（其他：計算或確認計算細節）。"""
    if reply.kind is AnswerKind.UNSUPPORTED:
        return "textbook"
    if reply.kind is AnswerKind.CLARIFICATION and ASK_MARKER in reply.answer:
        return "ask"
    return "compute"


def evaluate(problems: list[dict]) -> list[dict]:
    rows = []
    for problem in problems:
        start = time.perf_counter()
        actual = route_of(answer(problem["question"]))
        rows.append({**problem, "actual": actual, "seconds": round(time.perf_counter() - start, 1)})
    return rows


def report(rows: list[dict]) -> str:
    passed = sum(row["actual"] == row["route"] for row in rows)
    lines = [f"# 分流評估：{passed} / {len(rows)}", "", "| 題號 | 結果 | 應該 | 實際 | 秒 | 題目 |", "|---|---|---|---|---|---|"]
    for row in rows:
        mark = "✅" if row["actual"] == row["route"] else "❌"
        question = row["question"].replace("|", "\\|")[:50]
        lines.append(f"| {row['id']} | {mark} | {row['route']} | {row['actual']} | {row['seconds']} | {question} |")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    args = parser.parse_args()
    problems = json.loads(args.dataset.read_text(encoding="utf-8"))["problems"]
    print(report(evaluate(problems)))


if __name__ == "__main__":
    main()
