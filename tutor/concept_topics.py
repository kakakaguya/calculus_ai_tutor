"""解題用到的規則／運算 → 課本主題（英文用來檢索英文課本，中文用來告訴 LLM 要說明哪些觀念）。

只列出值得說明的觀念；「常數的導數」這類基本公式不列，避免檢索結果被稀釋。
"""

from mathcore.schema import Operation, SolutionStep

MAX_TOPICS = 4

RULE_TOPICS: dict[str, tuple[str, str]] = {
    "product_rule": ("The Product Rule", "乘積法則"),
    "quotient_rule": ("The Quotient Rule", "商法則"),
    "chain_rule": ("The Chain Rule", "連鎖律"),
    "power_rule": ("The Power Rule", "冪次法則"),
    "logarithmic_differentiation": ("Logarithmic Differentiation", "對數微分法"),
    "implicit_function": ("Implicit Differentiation", "隱函數微分"),
    "implicit_differentiation": ("Implicit Differentiation", "隱函數微分"),
    "partial_derivative": ("Partial Derivatives", "偏導數"),
    "u_substitution": ("The Substitution Rule", "變數代換"),
    "integration_by_parts": ("Integration by Parts", "分部積分"),
    "cyclic_integration_by_parts": ("Integration by Parts", "分部積分"),
    "partial_fractions": ("The Method of Partial Fractions", "部分分式"),
    "trig_substitution": ("Trigonometric Substitution", "三角代換"),
    "rewrite": ("Trigonometric Integrals", "三角函數的積分"),
    "fundamental_theorem": ("The Fundamental Theorem of Calculus", "微積分基本定理"),
    "fundamental_theorem_part1": ("The Fundamental Theorem of Calculus", "微積分基本定理"),
    "improper_integral": ("Improper Integrals", "瑕積分"),
}

OPERATION_TOPICS: dict[Operation, tuple[str, str]] = {
    Operation.DIFFERENTIATE: ("derivatives", "導數"),
    Operation.IMPLICIT_DIFFERENTIATE: ("Implicit Differentiation", "隱函數微分"),
    Operation.GRADIENT: ("Directional Derivatives and the Gradient Vector", "梯度"),
    Operation.DIRECTIONAL_DERIVATIVE: ("Directional Derivatives and the Gradient Vector", "方向導數與梯度"),
    Operation.INTEGRATE: ("integrals", "積分"),
    Operation.LIMIT: ("limits", "極限"),
    Operation.SERIES: ("Taylor and Maclaurin Series", "泰勒級數"),
}


# 本身就是整題主軸的觀念：檢索課本時只用它（加上其他規則名稱反而會找到別的章節）
PRIMARY_TOPICS = frozenset({"Implicit Differentiation", "Directional Derivatives and the Gradient Vector"})


def search_topics(topics: tuple[str, ...]) -> tuple[str, ...]:
    """檢索課本用的主題：有主軸觀念時只用它，否則用全部主題。"""
    primary = [t for t in topics if t in PRIMARY_TOPICS]
    return tuple(primary[:1]) or topics


def _rules(steps: tuple[SolutionStep, ...]) -> list[str]:
    found: list[str] = []

    def walk(step: SolutionStep) -> None:
        found.append(step.rule)
        for sub in step.substeps:
            walk(sub)

    for step in steps:
        walk(step)
    return found


def topics_from(operations: list[Operation], steps: tuple[SolutionStep, ...] = ()) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """依解題步驟的規則（優先）與運算，回傳（英文主題, 中文主題），去除重複、最多 MAX_TOPICS 個。"""
    pairs = [RULE_TOPICS[rule] for rule in _rules(steps) if rule in RULE_TOPICS]
    pairs += [OPERATION_TOPICS[op] for op in operations if op in OPERATION_TOPICS]
    # 主軸觀念（例如隱函數微分、梯度）排在最前面
    unique = sorted(dict.fromkeys(pairs), key=lambda pair: pair[0] not in PRIMARY_TOPICS)[:MAX_TOPICS]
    return tuple(english for english, _ in unique), tuple(chinese for _, chinese in unique)


def has_rule_topics(steps: tuple[SolutionStep, ...]) -> bool:
    return any(rule in RULE_TOPICS for rule in _rules(steps))
