"""從解答草稿找出用到的解題方法，拿來檢索課本。

計算題的題目幾乎只有算式，用題目檢索只會比對到式子裡的函數（e、sin），找到雙曲函數、三角函數的章節，
而不是解題用的方法（分部積分、羅必達法則）。草稿寫完才檢索，所以可以從草稿裡找方法名稱加進查詢。
方法名稱取自各計算 Skill 的「步驟名稱」表，太籠統的步驟（整理、常數倍、代入求值）不算。
對照實驗見 data/quality_runs/sympy_ab/report.md「網頁版一般模式的引用檢查」。
"""

import re
from collections.abc import Iterable

STEP_TABLE_TITLE = "## 步驟名稱"
MAX_METHODS = 3  # 查詢只加最常用的幾個方法，太多會稀釋相似度
GENERIC_STEPS = frozenset({
    "步驟名稱", "整理", "加法法則", "常數倍", "常數倍法則", "冪次法則", "基本積分公式", "移項", "代換",
    "直接代入", "代入求值", "代入點", "比較大小", "還原", "求長度", "換回原變數", "換上下限", "提公因式",
    "寫出一般項", "計算係數", "調整起始項", "內積", "單位向量",
})
# 草稿裡常見的其他寫法 → Skill 用的名稱
ALIASES = {"鏈鎖律": "連鎖律", "洛必達法則": "羅必達法則", "羅必塔法則": "羅必達法則"}
_ROW = re.compile(r"^\|\s*([^|]+?)\s*\|")
_DIVIDER = re.compile(r"^-+$")


def _step_rows(body: str) -> list[str]:
    """「## 步驟名稱」那一節表格每一列的第一欄（含表頭）。"""
    section = body.split(STEP_TABLE_TITLE, 1)[1] if STEP_TABLE_TITLE in body else ""
    section = section.split("\n## ", 1)[0]
    return [match.group(1) for match in (_ROW.match(line.strip()) for line in section.splitlines()) if match]


def method_names(bodies: Iterable[str]) -> tuple[str, ...]:
    """各 Skill 步驟名稱表裡的方法名稱，「A／B」拆成兩個，去掉太籠統的與重複的。"""
    names = (part.strip() for body in bodies for cell in _step_rows(body) for part in cell.split("／"))
    return tuple(dict.fromkeys(name for name in names
                               if name and not _DIVIDER.match(name) and name not in GENERIC_STEPS))


def methods_in_draft(draft: str, names: Iterable[str], limit: int = MAX_METHODS) -> tuple[str, ...]:
    """草稿用到的方法：出現次數多的在前，次數相同時先出現的在前；被較長名稱包含的（代換 ⊂ 三角代換）不算。"""
    text = draft
    for other, name in ALIASES.items():
        text = text.replace(other, name)
    found = [name for name in dict.fromkeys(names) if name in text]
    specific = [name for name in found if not any(name != longer and name in longer for longer in found)]
    ranked = sorted(specific, key=lambda name: (-text.count(name), text.index(name)))
    return tuple(ranked[:limit])


def search_query(question: str, methods: tuple[str, ...]) -> str:
    """檢索用的查詢：方法名稱放前面，再接題目；沒有找到方法時就用題目。"""
    return f"{'、'.join(methods)}：{question}" if methods else question
