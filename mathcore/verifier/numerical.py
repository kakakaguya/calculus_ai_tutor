"""數值驗證：在多個取樣點上用高精度數值（mpmath）比較兩個函數。

數值檢查不是證明，但能抓出大多數錯誤，也能在 simplify 證明不出來時提供證據。
取樣點刻意避開 0、1 這類特殊值，並跳過原函數無定義的點。
"""

from collections.abc import Callable
from dataclasses import dataclass

import mpmath as mp
import sympy as sp
from sympy.core.function import AppliedUndef

DPS = 30  # 數值計算的有效位數
MIN_AGREEING_POINTS = 3  # 至少要有這麼多點一致，才算有數值證據
RELATIVE_TOLERANCE = mp.mpf("1e-8")
SAMPLE_VALUES = ("0.37", "1.13", "-0.83", "2.71", "-1.91", "0.61", "3.3", "-2.6", "5.7", "0.05", "-4.2", "1.7")

Point = tuple[mp.mpf, ...]
NumericFunction = Callable[[Point], mp.mpf | None]


@dataclass(frozen=True)
class Comparison:
    """數值比較的統計結果。

    agreed：一致的點數
    mismatches：不一致的點（描述文字）
    domain_gaps：原函數有定義、但待驗證結果無定義的點（常見於少了絕對值）
    required：至少要幾個點一致才算有數值證據
    """

    agreed: int = 0
    mismatches: tuple[str, ...] = ()
    domain_gaps: tuple[str, ...] = ()
    required: int = MIN_AGREEING_POINTS


def as_real(value: object) -> mp.mpf | None:
    """把計算結果轉成有限實數；複數（虛部不可忽略）、無窮大、NaN 一律視為「無定義」回傳 None。"""
    try:
        number = mp.mpmathify(value)
    except (TypeError, ValueError):
        return None
    if isinstance(number, mp.mpc):
        if abs(number.imag) > mp.mpf("1e-20") * max(1, abs(number.real)):
            return None
        number = number.real
    return number if mp.isfinite(number) else None


def can_evaluate(expr: sp.Basic) -> bool:
    """含未知函數（如 y(x)）、未計算的導數或積分時，無法代入數字計算。"""
    return not expr.has(AppliedUndef, sp.Derivative, sp.Integral, sp.Order)


def make_function(expr: sp.Basic, symbols: tuple[sp.Symbol, ...], dps: int = DPS) -> NumericFunction | None:
    """把 SymPy 式子轉成數值函數：輸入取樣點，回傳實數值或 None（該點無定義）。無法轉換時回傳 None。"""
    if not can_evaluate(expr):
        return None
    try:
        compiled = sp.lambdify(symbols, expr, modules="mpmath")
    except Exception:  # 少見的函數 mpmath 不支援
        return None

    def call(point: Point) -> mp.mpf | None:
        try:
            # 不能降低精度：數值微分（mp.diff）會暫時提高精度來計算，這裡要跟著用更高的精度
            with mp.workdps(max(dps, mp.mp.dps)):
                return as_real(compiled(*point))
        except Exception:  # 除以零、超出定義域等：視為該點無定義
            return None

    return call


def numeric_derivative(function: NumericFunction, index: int, order: int) -> NumericFunction:
    """用數值微分求第 index 個變數的 order 階導數（不依賴 SymPy 的微分，作為獨立檢查）。"""

    def call(point: Point) -> mp.mpf | None:
        def along(t: mp.mpf) -> mp.mpf:
            value = function(point[:index] + (t,) + point[index + 1 :])
            if value is None:
                raise ValueError("outside domain")
            return value

        try:
            with mp.workdps(DPS):
                return as_real(mp.diff(along, point[index], order))
        except Exception:
            return None

    return call


def sample_points(symbols: tuple[sp.Symbol, ...], domain: sp.Set | None = None) -> list[Point]:
    """產生取樣點。單變數時可用 domain（例如 x > 0）過濾；多變數時把取樣值錯開組合。"""
    values = [sp.Rational(v) for v in SAMPLE_VALUES]
    if len(symbols) == 1 and domain is not None:
        values = [v for v in values if domain.contains(v) is sp.true]
    count = len(values)
    if not symbols:
        return [()]
    with mp.workdps(DPS):
        return [
            tuple(mp.mpf(str(values[(i + 3 * j) % count])) for j in range(len(symbols)))
            for i in range(count)
        ]


def close(a: mp.mpf, b: mp.mpf, tolerance: mp.mpf = RELATIVE_TOLERANCE) -> bool:
    """相對誤差在容許範圍內（數值接近 0 時改用絕對誤差）。"""
    return abs(a - b) <= tolerance * max(1, abs(a), abs(b))


def describe(symbols: tuple[sp.Symbol, ...], point: Point) -> str:
    return ", ".join(f"{s}={mp.nstr(v, 6)}" for s, v in zip(symbols, point)) or "常數"


def compare(
    expected: NumericFunction,
    candidate: NumericFunction,
    symbols: tuple[sp.Symbol, ...],
    points: list[Point],
) -> Comparison:
    """在每個取樣點比較 expected 與 candidate。

    - expected 無定義：跳過該點（不在原題目的定義域內）
    - expected 有定義但 candidate 無定義：記為 domain_gaps
    - 兩者都有定義：比較是否接近
    """
    agreed = 0
    mismatches: list[str] = []
    gaps: list[str] = []
    for point in points:
        want = expected(point)
        if want is None:
            continue
        got = candidate(point)
        if got is None:
            gaps.append(describe(symbols, point))
        elif close(want, got):
            agreed += 1
        else:
            mismatches.append(f"{describe(symbols, point)}：應為 {mp.nstr(want, 8)}，結果為 {mp.nstr(got, 8)}")
    return Comparison(agreed=agreed, mismatches=tuple(mismatches), domain_gaps=tuple(gaps))


def to_mp(value: sp.Basic, dps: int = DPS) -> mp.mpf:
    """SymPy 數值 → mpmath 數值（無窮大轉成 mp.inf）。"""
    if value is sp.oo:
        return mp.inf
    if value is -sp.oo:
        return -mp.inf
    with mp.workdps(dps):
        return mp.mpf(str(sp.N(value, dps)))
