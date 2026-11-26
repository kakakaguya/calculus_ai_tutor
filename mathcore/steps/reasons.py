"""每個解題步驟「為什麼要這樣做」的說明，依規則與各部分自動產生（不經過 LLM，所以一定和步驟一致）。

說明中的式子用 \\( \\) 包住的 LaTeX，前端由 MathJax 顯示。
模板需要的部分不存在時（例如微分與積分共用規則代號但 parts 不同），改用不含式子的通用說明。
"""

from collections.abc import Mapping

import sympy as sp

from mathcore.printing import to_latex

_BASIC_FORMULA = "這是基本函數，直接套用公式。"

# 規則代號 → 含式子的說明（{名稱} 會換成 parts 中對應式子的 LaTeX）
_TEMPLATES: dict[str, str] = {
    "product_rule": "\\({u}\\) 和 \\({v}\\) 兩個含變數的式子相乘，不能分開微分，所以用乘積法則：兩邊輪流微分再相加。",
    "quotient_rule": "分子 \\({u}\\) 和分母 \\({v}\\) 都含有變數，所以用商法則。",
    "chain_rule": "這是合成函數：外層是 \\({outer}\\)、內層是 \\({inner}\\)。先把內層當成一個整體對外層微分，再乘上內層的導數。",
    "power_rule": "這是變數的 \\({n}\\) 次方，直接套用冪次法則。",
    "constant_multiple": "常數 \\({c}\\) 可以先提出來，只處理剩下的部分。",
    "exponential_base": "底數 \\({a}\\) 是常數、指數含有變數，套用指數函數的公式（要乘上 \\(\\ln {a}\\)）。",
    "logarithmic_differentiation": "底數和指數都含有變數，冪次法則和指數公式都不能直接用，所以先取對數：\\(\\ln y = {ln y}\\)，再對兩邊微分。",
    "u_substitution": "被積函數裡有 \\({u}\\) 和它的導數（可以差一個常數倍），令 \\(u = {u}\\) 就能化成簡單的積分。",
    "integration_by_parts": "被積函數是兩種不同類型函數的乘積，令 \\(u = {u}\\)、\\(dv = {dv}\\,dx\\)，用分部積分換成比較好積的積分。",
    "implicit_differentiation": "方程式不容易（或不能）解成 \\({dependent} = f({variable})\\) 的形式，所以把 \\({dependent}\\) 看成 \\({variable}\\) 的函數，等號兩邊直接對 \\({variable}\\) 微分；含 \\({dependent}\\) 的項都要用連鎖律乘上 \\({dependent}'\\)。",
    "solve_for_derivative": "微分後的式子對 \\({dependent}'\\) 是一次式：把含 \\({dependent}'\\) 的項移到同一邊、其餘移到另一邊，再除以 \\({dependent}'\\) 的係數 \\({coefficient}\\)（只在係數不為 0 的點成立）。",
    "implicit_second_derivative": "\\({dependent}'\\) 的式子裡仍然含有 \\({dependent}\\)，再對 \\({variable}\\) 微分時 \\({dependent}\\) 也要乘上 \\({dependent}'\\)，最後把剛才求出的 \\({dependent}'\\) 代回去。",
    "substitute_point": "題目要的是在點 \\({point}\\) 的值（例如切線斜率），所以把 \\({variable}\\) 和 \\({dependent}\\) 的座標同時代入剛才求出的式子。",
    "partial_derivative": "對 \\({variable}\\) 偏微分時，把其他變數都當成常數，再用一般的微分規則。",
    "evaluate_at_point": "題目要的是在點 \\({point}\\) 的值，所以把每個變數換成點的座標。",
    "unit_vector": "方向導數要用長度為 1 的方向向量，所以先把方向向量除以它的長度 \\({length}\\)。",
    "fundamental_theorem_part1": "積分範圍的端點含有 \\({variable}\\)，不用先算出積分，直接用微積分基本定理：{how}",
    "fundamental_theorem": "先求出反導函數 \\(F(x) = {F(x)}\\)，再用上限的值減去下限的值。",
}

# 規則代號 → 不含式子的說明（也是模板缺少部分時的備用說明）
_GENERIC: dict[str, str] = {
    "sum_rule": "式子是幾項相加減，可以逐項分別計算再加起來。",
    "constant_multiple": "常數倍可以先提出來，只處理剩下的部分。",
    "power_rule": "這是變數的次方，直接套用冪次公式。",
    "constant": "這一項是常數，直接套用常數的公式。",
    "identity": "變數本身的導數是 1。",
    "trig": _BASIC_FORMULA,
    "inverse_trig": _BASIC_FORMULA,
    "inverse_hyperbolic": _BASIC_FORMULA,
    "hyperbolic": _BASIC_FORMULA,
    "log_rule": _BASIC_FORMULA,
    "abs_rule": _BASIC_FORMULA,
    "exponential": _BASIC_FORMULA,
    "reciprocal": _BASIC_FORMULA,
    "exponential_base": "底數是常數、指數含有變數，套用指數函數的公式。",
    "implicit_function": "y 是 x 的函數，對它微分時要寫成 y'。",
    "implicit_differentiation": "把 y 看成 x 的函數，等號兩邊同時對 x 微分。",
    "solve_for_derivative": "把含 y' 的項移到同一邊，再除以 y' 的係數。",
    "implicit_second_derivative": "把 y' 再對 x 微分一次，並把 y' 代回。",
    "substitute_point": "把點的座標代入求出的式子。",
    "partial_derivative": "偏微分時把其他變數當成常數。",
    "gradient": "梯度就是把每個偏導數依序排成一個向量，它指向函數值增加最快的方向。",
    "evaluate_at_point": "把點的座標代入求出的式子。",
    "unit_vector": "方向導數要用長度為 1 的方向向量，所以先除以向量的長度。",
    "dot_product": "方向導數等於梯度和單位向量的內積：對應的分量相乘再相加，代表沿著這個方向的變化率。",
    "nth_derivative": "題目要求高階導數，把上一階的結果再微分一次。",
    "cyclic_integration_by_parts": "分部積分兩次後又出現原本的積分，把它移到等號同一邊就能解出來。",
    "partial_fractions": "被積函數是有理函數，先拆成簡單分式，每一項就能直接積分。",
    "rewrite": "先用恆等式改寫被積函數，讓它變成容易積分的形式。",
    "trig_substitution": "根號裡是二次式，用三角代換可以把根號消掉。",
    "sqrt_quadratic": "根號裡是二次式，套用對應的積分公式。",
    "complete_square": "先把二次式配方，才能套用公式。",
    "special_function": "這個積分沒有初等函數形式的答案，只能用特殊函數表示。",
    "improper_integral": "積分範圍有無窮大，先算到一個有限的 t，再讓 t 趨近無窮大取極限。",
    "piecewise": "答案會依參數的範圍不同，需要分段討論。",
}


class _LatexParts(dict):
    """format_map 用：取值時才轉成 LaTeX；缺少的部分拋出 KeyError，改用通用說明。"""

    def __missing__(self, key: str) -> str:
        raise KeyError(key)


def reason_for(rule: str, parts: Mapping[str, sp.Basic | str]) -> str:
    """產生某個規則的說明；沒有對應說明時回傳空字串。"""
    template = _TEMPLATES.get(rule)
    if template is not None:
        latex_parts = _LatexParts({k: v if isinstance(v, str) else to_latex(v) for k, v in parts.items()})
        try:
            return template.format_map(latex_parts)
        except KeyError:
            pass
    return _GENERIC.get(rule, "")
