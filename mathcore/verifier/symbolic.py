"""符號驗證：嘗試證明一個式子恆等於 0。

注意 simplify 不是萬能的：證明不出來（回傳 None）不代表式子不為 0，
例如 asin(x) + acos(x) - pi/2 恆為 0，但 simplify 化不掉。因此結果分成三種。
"""

import sympy as sp


def symbolic_zero(expr: sp.Basic) -> bool | None:
    """判斷 expr 是否恆等於 0。

    True：已證明恆為 0
    False：已證明不為 0（例如化簡後是非零常數）
    None：無法判斷，需要靠數值檢查
    """
    if expr == 0 or sp.expand(expr) == 0:
        return True
    simplified = sp.simplify(expr)
    if simplified == 0:
        return True
    if simplified.is_zero is False:
        return False
    return None
