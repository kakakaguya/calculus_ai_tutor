"""各種運算結果的驗證（直接對 SymPy 物件操作）。

每個驗證都盡量使用「與原計算不同」的方法，才能真正抓到錯誤：
- 微分：用數值微分（mpmath）比對，不只依賴 SymPy 的 diff
- 不定積分：把結果數值微分，看是否回到被積函數
- 定積分：用數值積分（mpmath.quad）比對
- 極限：從趨近點兩側代入越來越接近的數，觀察是否趨近結果
- 級數：檢查原函數與多項式的差距是否以正確的階數縮小
- 隱函數微分：在曲線上找實數點，對 y(x)（用 findroot 解出）做數值微分比對
"""

import mpmath as mp
import sympy as sp

from mathcore.schema import VerificationResult, VerificationStatus
from mathcore.verifier import decision
from mathcore.verifier.numerical import (
    DPS,
    MIN_AGREEING_POINTS,
    SAMPLE_VALUES,
    Comparison,
    Point,
    NumericFunction,
    as_real,
    close,
    compare,
    describe,
    make_function,
    numeric_derivative,
    sample_points,
    to_mp,
)
from mathcore.verifier.symbolic import symbolic_zero

_QUAD_TOLERANCE = mp.mpf("1e-6")
_LIMIT_DPS = 60  # 極限要代入非常接近的點，需要更高精度避免相消誤差
_LIMIT_STEPS = range(2, 13)  # 代入 10^-2 ... 10^-12（或 10^2 ... 10^12）
_SERIES_STEPS = ("1e-2", "1e-3", "1e-4")
_CURVE_GUESSES = ("0.5", "-0.5", "1.3", "-1.3", "2.2", "-2.2", "0.1")  # 在曲線上找點時 y 的起始猜測
_CURVE_POINTS = 4  # 曲線上最多取幾個點
_ON_CURVE = mp.mpf("1e-20")  # |F(x, y)| 小於這個值才算在曲線上


def _symbols(*exprs: sp.Basic, include: sp.Symbol | None = None) -> tuple[sp.Symbol, ...]:
    """收集所有式子中的變數（依名稱排序），並確保 include 在其中。"""
    found = set().union(*(e.free_symbols for e in exprs))
    if include is not None:
        found.add(include)
    return tuple(sorted(found, key=str))


def verify_derivative(f: sp.Expr, x: sp.Symbol, order: int, result: sp.Expr) -> VerificationResult:
    """驗證 result 是否為 f 對 x 的 order 階導數。

    符號：result 與 SymPy 重新微分的結果相減是否為 0
    數值：在取樣點用數值微分計算 f 的導數，與 result 比較
    """
    method = "symbolic_consistency+numerical_differentiation"
    symbolic = symbolic_zero(result - sp.diff(f, x, order))
    symbols = _symbols(f, result, include=x)
    # 含積分（上下限含變數）時，先算出積分才能做數值微分；算不出來就只靠符號檢查
    numeric_f = f.doit() if f.has(sp.Integral) else f
    f_numeric, result_numeric = make_function(numeric_f, symbols), make_function(result, symbols)
    comparison = None
    if f_numeric and result_numeric:
        expected = numeric_derivative(f_numeric, symbols.index(x), order)
        comparison = compare(expected, result_numeric, symbols, sample_points(symbols))
    return decision.decide(method, symbolic, comparison)


def verify_antiderivative(f: sp.Expr, x: sp.Symbol, antiderivative: sp.Expr) -> VerificationResult:
    """驗證 antiderivative 是否為 f 的反導函數：把它微分，看是否回到 f。

    若結果在原函數有定義的地方無定義（例如 ∫1/x 給 log(x)，在 x<0 無定義），
    會降為 PARTIALLY_VERIFIED 並提醒可能缺少絕對值。
    """
    method = "derivative_of_result+numerical_differentiation"
    symbolic = symbolic_zero(sp.diff(antiderivative, x) - f)
    symbols = _symbols(f, antiderivative, include=x)
    f_numeric, anti_numeric = make_function(f, symbols), make_function(antiderivative, symbols)
    comparison = None
    if f_numeric and anti_numeric:
        derivative = numeric_derivative(anti_numeric, symbols.index(x), 1)
        comparison = compare(f_numeric, derivative, symbols, sample_points(symbols))
    return decision.decide(method, symbolic, comparison)


def verify_definite_integral(f: sp.Expr, x: sp.Symbol, lower: sp.Expr, upper: sp.Expr, value: sp.Expr) -> VerificationResult:
    """用數值積分（mpmath.quad）驗證定積分的值。

    - 結果為無窮大（發散）：無法用數值積分驗證
    - 數值積分自己的誤差估計過大（被積函數有尖點或奇點）：回報無法驗證，而不是判定錯誤
    數值一致只算部分驗證（數值積分不是證明）。
    """
    method = "numerical_quadrature(mpmath.quad)"
    value, lower, upper = sp.sympify(value), sp.sympify(lower), sp.sympify(upper)
    if value.is_infinite or value.has(sp.zoo, sp.nan):
        return decision.unable(method, "結果為無窮大（積分發散），無法以數值積分驗證")
    if f.free_symbols - {x}:
        return decision.unable(method, "被積函數含其他參數，無法以數值積分驗證")
    integrand = make_function(f, (x,))
    if integrand is None:
        return decision.unable(method, "被積函數無法數值計算")

    def strict(t: mp.mpf) -> mp.mpf:
        result = integrand((t,))
        if result is None:
            raise ValueError("outside domain")
        return result

    try:
        with mp.workdps(DPS):
            estimate, error = mp.quad(strict, [to_mp(lower), to_mp(upper)], error=True)
            target = to_mp(value)
    except Exception:
        return decision.unable(method, "數值積分失敗（區間內可能有奇點）")
    scale = max(1, abs(target))
    if error > _QUAD_TOLERANCE * scale:
        return decision.unable(method, f"數值積分誤差過大（約 {mp.nstr(error, 3)}），被積函數可能有尖點、奇點或振盪太快")
    if close(estimate, target, _QUAD_TOLERANCE):
        return decision.partial(method, f"數值積分結果 {mp.nstr(estimate, 12)} 與答案一致")
    return decision.failed(method, f"數值積分結果為 {mp.nstr(estimate, 12)}，與答案 {mp.nstr(target, 12)} 不符")


def _approach_points(point: sp.Expr, side: str) -> list[mp.mpf]:
    """產生越來越接近趨近點的數列：有限點用 p ± 10^-k，無窮遠用 ±10^k。"""
    with mp.workdps(_LIMIT_DPS):
        if point is sp.oo:
            return [mp.mpf(10) ** k for k in _LIMIT_STEPS]
        if point is -sp.oo:
            return [-(mp.mpf(10) ** k) for k in _LIMIT_STEPS]
        center = to_mp(point, _LIMIT_DPS)
        sign = 1 if side == "+" else -1
        return [center + sign * mp.mpf(10) ** -k for k in _LIMIT_STEPS]


def _side_verdict(values: list[mp.mpf | None], claimed: sp.Expr) -> str:
    """判斷單側數列的趨勢：agree（趨近答案）、disagree（明顯趨近別的值）、unclear（看不出來）。"""
    valid = [v for v in values if v is not None]
    if len(valid) < 4:
        return "unclear"
    last, previous, earlier = valid[-1], valid[-2], valid[-3]
    converged = abs(last - previous) < mp.mpf("1e-8") * max(1, abs(last))
    if claimed in (sp.oo, -sp.oo):
        sign = 1 if claimed is sp.oo else -1
        if last * sign > 1e6 and abs(last) > abs(earlier):
            return "agree"
        if converged or (abs(last) > 1e6 and last * sign < 0):
            return "disagree"
        return "unclear"
    target = to_mp(claimed, _LIMIT_DPS)
    scale = max(1, abs(target))
    if abs(last - target) < mp.mpf("1e-6") * scale and abs(previous - target) < mp.mpf("1e-4") * scale:
        return "agree"
    if converged or abs(last) > 1e8:
        return "disagree"
    return "unclear"


def verify_limit(f: sp.Expr, x: sp.Symbol, point: sp.Expr, direction: str, value: sp.Expr) -> VerificationResult:
    """從趨近點的單側或兩側代入越來越接近的數，觀察函數值是否趨近 value。

    收斂很慢的極限（例如 1/ln(x) 在 0⁺）看不出趨勢時回報無法驗證，不會誤判為錯誤。
    數值趨勢一致只算部分驗證。
    """
    method = "numerical_approach"
    point, value = sp.sympify(point), sp.sympify(value)
    if f.free_symbols - {x}:
        return decision.unable(method, "函數含其他參數，無法以數值趨近驗證")
    function = make_function(f, (x,), dps=_LIMIT_DPS)
    if function is None:
        return decision.unable(method, "函數無法數值計算")
    sides = ("+",) if point.is_infinite else {"+-": ("+", "-"), "+": ("+",), "-": ("-",)}[direction]
    verdicts = {side: _side_verdict([function((t,)) for t in _approach_points(point, side)], value) for side in sides}
    if "disagree" in verdicts.values():
        bad = [s for s, v in verdicts.items() if v == "disagree"][0]
        side_name = "右側" if bad == "+" else "左側"
        return decision.failed(method, f"從{side_name}代入接近的值，函數明顯不趨近 {value}")
    if all(v == "agree" for v in verdicts.values()):
        return decision.partial(method, f"從趨近點附近代入數值，函數值趨近 {value}")
    return decision.unable(method, "數值趨近的趨勢不明顯（可能收斂很慢），無法判斷")


def _series_numeric(f: sp.Expr, polynomial: sp.Expr, x: sp.Symbol, point: sp.Expr, order: int) -> Comparison | None:
    """檢查 |f - 多項式| 是否隨 h 縮小而以約 h^order 的速度變小（h = 10^-2, 10^-3, 10^-4）。"""
    if point.is_infinite or (f.free_symbols | polynomial.free_symbols) - {x}:
        return None
    difference = make_function(f - polynomial, (x,))
    if difference is None:
        return None
    center = to_mp(point)
    gaps = [difference((center + mp.mpf(h),)) for h in _SERIES_STEPS]
    if any(g is None for g in gaps):
        return None
    threshold = mp.mpf(10) ** (-(order - mp.mpf("0.5")))
    agreed, mismatches = 0, []
    for big, small in zip(gaps, gaps[1:]):
        if abs(small) < mp.mpf("1e-25") or abs(small) <= abs(big) * threshold:
            agreed += 1
        else:
            mismatches.append(f"誤差沒有以 h^{order} 的速度縮小（{mp.nstr(abs(big), 3)} → {mp.nstr(abs(small), 3)}）")
    return Comparison(agreed=agreed, mismatches=tuple(mismatches), required=len(_SERIES_STEPS) - 1)


def verify_series(f: sp.Expr, x: sp.Symbol, point: sp.Expr, order: int, expansion: sp.Expr) -> VerificationResult:
    """驗證級數展開：原函數減去展開多項式後，在展開中心附近的低階項必須全部為 0。"""
    method = "remainder_order_check"
    point = sp.sympify(point)
    polynomial = expansion.removeO()
    remainder = sp.simplify(sp.series(f - polynomial, x, point, order).removeO())
    symbolic = remainder == 0
    return decision.decide(method, symbolic, _series_numeric(f, polynomial, x, point, order))


def verify_equivalent(candidate: sp.Expr, expected: sp.Expr, domain: sp.Set | None = None) -> VerificationResult:
    """檢查兩個式子是否等價（化簡、展開、因式分解、代入的結果，或學生答案）。

    domain：單變數時的限制範圍（例如 x > 0），數值檢查只在範圍內取樣。
    """
    method = "symbolic_equivalence+numerical_sampling"
    symbolic = symbolic_zero(candidate - expected)
    symbols = _symbols(candidate, expected)
    expected_numeric, candidate_numeric = make_function(expected, symbols), make_function(candidate, symbols)
    comparison = None
    if expected_numeric and candidate_numeric:
        comparison = compare(expected_numeric, candidate_numeric, symbols, sample_points(symbols, domain))
    return decision.decide(method, symbolic, comparison)


def verify_evaluation(exact: sp.Expr, value: sp.Expr, precision: int) -> VerificationResult:
    """以更高精度重新計算，確認數值結果的有效位數正確。"""
    method = "recompute_higher_precision"
    reference = sp.N(exact, precision + 10)
    tolerance = sp.Float(10) ** (-(precision - 2))
    if abs(reference - sp.sympify(value)) <= tolerance * max(1, abs(reference)):
        return decision.verified(method, f"以 {precision + 10} 位精度重新計算，結果一致")
    return decision.failed(method, f"以更高精度重新計算得到 {sp.N(reference, precision)}，與結果不符")


def _root_on_curve(F: NumericFunction, x0: mp.mpf, guess: mp.mpf) -> mp.mpf | None:
    """固定 x = x0，用 findroot 解 F(x0, y) = 0；沒有收斂到實數解時回傳 None。"""

    def along(t: mp.mpf) -> mp.mpf:
        value = F((x0, t))
        if value is None:
            raise ValueError("outside domain")
        return value

    try:
        with mp.workdps(max(DPS, mp.mp.dps)):
            root = as_real(mp.findroot(along, guess))
            if root is None or abs(along(root)) > _ON_CURVE:
                return None
            return root
    except Exception:  # 不收斂、超出定義域
        return None


def _curve_points(F: NumericFunction, answer: NumericFunction) -> list[Point]:
    """在曲線 F(x, y) = 0 上找幾個實數點（每個 x 取一個 y），且答案在該點有定義。"""
    points: list[Point] = []
    with mp.workdps(DPS):
        for text in SAMPLE_VALUES:
            x0 = mp.mpf(text)
            for guess in _CURVE_GUESSES:
                y0 = _root_on_curve(F, x0, mp.mpf(guess))
                if y0 is not None and answer((x0, y0)) is not None:
                    points.append((x0, y0))
                    break
            if len(points) >= _CURVE_POINTS:
                break
    return points


def _implicit_comparison(F: sp.Expr, x: sp.Symbol, y: sp.Symbol, order: int, answer: sp.Expr) -> Comparison | None:
    """數值比較：在曲線上的點，把 y(x) 當成「解 F(x, y) = 0 得到的函數」直接數值微分。"""
    if (F.free_symbols | answer.free_symbols) - {x, y}:
        return None  # 含其他參數，無法找曲線上的點
    F_numeric, answer_numeric = make_function(F, (x, y)), make_function(answer, (x, y))
    if F_numeric is None or answer_numeric is None:
        return None
    agreed, mismatches = 0, []
    for x0, y0 in _curve_points(F_numeric, answer_numeric):

        def y_of(t: mp.mpf, start: mp.mpf = y0) -> mp.mpf:
            root = _root_on_curve(F_numeric, t, start)
            if root is None:
                raise ValueError("left the curve")
            return root

        try:
            with mp.workdps(DPS):
                expected = mp.diff(y_of, x0, order)
        except Exception:
            continue
        got = answer_numeric((x0, y0))
        if close(expected, got):
            agreed += 1
        else:
            where = f"曲線上的點 ({mp.nstr(x0, 6)}, {mp.nstr(y0, 6)})"
            mismatches.append(f"{where}：數值微分為 {mp.nstr(expected, 8)}，結果為 {mp.nstr(got, 8)}")
    return Comparison(agreed=agreed, mismatches=tuple(mismatches))


def verify_implicit_derivative(F: sp.Expr, x: sp.Symbol, y: sp.Symbol, order: int, answer: sp.Expr) -> VerificationResult:
    """驗證 answer 是否為曲線 F(x, y) = 0 的 dʸ/dxⁿ（n = order）。

    符號：與 SymPy 的 idiff（另一套實作）相減是否為 0
    數值：在曲線上找實數點，用 findroot 解出 y(x) 後做數值微分，與 answer 比較
    """
    method = "symbolic_consistency(idiff)+numerical_differentiation_on_curve"
    try:
        symbolic = symbolic_zero(answer - sp.idiff(F, y, x, order))
    except Exception:  # idiff 無法處理的式子：只靠數值檢查
        symbolic = None
    return decision.decide(method, symbolic, _implicit_comparison(F, x, y, order, answer))


def verify_implicit_at_point(
    F: sp.Expr, x: sp.Symbol, y: sp.Symbol, order: int, general: sp.Expr, point: dict[sp.Symbol, sp.Expr], value: sp.Expr
) -> VerificationResult:
    """驗證導數的式子（同 verify_implicit_derivative），再確認代入點的值正確。"""
    result = verify_implicit_derivative(F, x, y, order, general)
    if result.status is VerificationStatus.FAILED:
        return result
    if symbolic_zero(general.subs(point, simultaneous=True) - value) is False:
        return decision.failed(result.method + "+substitution", "導數的式子正確，但代入點後的值不符")
    return result


def _directional_comparison(
    f: sp.Expr, xs: tuple[sp.Symbol, ...], u: tuple[sp.Expr, ...], claimed: sp.Expr, point: dict[sp.Symbol, sp.Expr] | None
) -> Comparison | None:
    """數值比較：沿著 u 方向走，對 g(t) = f(P + t·u) 在 t = 0 做數值微分（不經過偏導數）。

    有指定點時只比較那一點；否則在多個取樣點比較（claimed 是以變數表示的式子）。
    """
    if (f.free_symbols | claimed.free_symbols) - set(xs):
        return None
    f_numeric, claimed_numeric = make_function(f, xs), make_function(claimed, xs)
    if f_numeric is None or claimed_numeric is None:
        return None
    with mp.workdps(DPS):
        direction = tuple(to_mp(c) for c in u)
        points = [tuple(to_mp(point[x]) for x in xs)] if point is not None else sample_points(xs)
    agreed, mismatches, gaps = 0, [], []
    for p in points:
        if f_numeric(p) is None:
            continue

        def along(t: mp.mpf, base: Point = p) -> mp.mpf:
            value = f_numeric(tuple(b + t * d for b, d in zip(base, direction)))
            if value is None:
                raise ValueError("outside domain")
            return value

        try:
            with mp.workdps(DPS):
                expected = mp.diff(along, 0)
        except Exception:
            continue
        got = claimed_numeric(p)
        if got is None:
            gaps.append(describe(xs, p))
        elif close(expected, got):
            agreed += 1
        else:
            mismatches.append(f"{describe(xs, p)}：沿方向數值微分為 {mp.nstr(expected, 8)}，結果為 {mp.nstr(got, 8)}")
    required = 1 if point is not None else MIN_AGREEING_POINTS
    return Comparison(agreed=agreed, mismatches=tuple(mismatches), domain_gaps=tuple(gaps), required=required)


def _expected_directional(f: sp.Expr, xs: tuple[sp.Symbol, ...], u: tuple[sp.Expr, ...], point: dict | None) -> sp.Expr:
    expected = sum(sp.diff(f, x) * c for x, c in zip(xs, u))
    return expected if point is None else expected.subs(point, simultaneous=True)


def verify_directional_derivative(
    f: sp.Expr, xs: tuple[sp.Symbol, ...], u: tuple[sp.Expr, ...], value: sp.Expr, point: dict[sp.Symbol, sp.Expr] | None
) -> VerificationResult:
    """驗證方向導數 D_u f（u 是單位向量）。

    符號：與 ∇f · u 相減是否為 0
    數值：直接對 f(P + t·u) 在 t = 0 數值微分，不經過偏導數，是獨立的檢查
    """
    method = "symbolic_consistency+numerical_differentiation_along_direction"
    symbolic = symbolic_zero(value - _expected_directional(f, xs, u, point))
    return decision.decide(method, symbolic, _directional_comparison(f, xs, u, value, point))


def verify_gradient(
    f: sp.Expr, xs: tuple[sp.Symbol, ...], components: tuple[sp.Expr, ...], point: dict[sp.Symbol, sp.Expr] | None
) -> VerificationResult:
    """驗證梯度：每個分量都是沿著該座標軸方向的方向導數。"""
    method = "symbolic_consistency+numerical_differentiation_along_axes"
    if len(components) != len(xs):
        return decision.failed(method, f"梯度應該有 {len(xs)} 個分量，結果有 {len(components)} 個")
    symbolic: bool | None = True
    agreed, mismatches, gaps, required = 0, [], [], 0
    for i, component in enumerate(components):
        axis = tuple(sp.Integer(1 if j == i else 0) for j in range(len(xs)))
        proof = symbolic_zero(component - _expected_directional(f, xs, axis, point))
        symbolic = False if proof is False or symbolic is False else (symbolic and proof)
        comparison = _directional_comparison(f, xs, axis, component, point)
        if comparison is None:
            continue
        agreed, required = agreed + comparison.agreed, required + comparison.required
        mismatches += [f"∂f/∂{xs[i]}，{m}" for m in comparison.mismatches]
        gaps += list(comparison.domain_gaps)
    comparison = Comparison(agreed, tuple(mismatches), tuple(gaps), required) if required else None
    return decision.decide(method, symbolic, comparison)
