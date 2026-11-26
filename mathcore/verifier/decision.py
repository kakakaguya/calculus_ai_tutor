"""把符號與數值檢查的證據，整理成最終的驗證狀態。

判定原則（寧可保守，不誇大）：
- VERIFIED：符號證明成立，且數值檢查沒有矛盾
- PARTIALLY_VERIFIED：只有數值證據支持；或符號成立但結果在部分點無定義
- FAILED：符號證明不相等，或數值檢查明確不一致
- UNABLE_TO_VERIFY：證據不足，或符號與數值結果互相矛盾
"""

from mathcore.schema import VerificationResult, VerificationStatus
from mathcore.verifier.numerical import Comparison

_DOMAIN_GAP_WARNING = "結果在部分原題目有定義的點上無定義（例如 {point}），可能缺少絕對值或定義域條件"


def verified(method: str, details: str, warnings: tuple[str, ...] = ()) -> VerificationResult:
    return VerificationResult(status=VerificationStatus.VERIFIED, method=method, details=details, warnings=warnings)


def partial(method: str, details: str, warnings: tuple[str, ...] = ()) -> VerificationResult:
    return VerificationResult(status=VerificationStatus.PARTIALLY_VERIFIED, method=method, details=details, warnings=warnings)


def failed(method: str, details: str, warnings: tuple[str, ...] = ()) -> VerificationResult:
    return VerificationResult(status=VerificationStatus.FAILED, method=method, details=details, warnings=warnings)


def unable(method: str, details: str, warnings: tuple[str, ...] = ()) -> VerificationResult:
    return VerificationResult(status=VerificationStatus.UNABLE_TO_VERIFY, method=method, details=details, warnings=warnings)


def decide(method: str, symbolic: bool | None, comparison: Comparison | None) -> VerificationResult:
    """依符號檢查（True／False／None）與數值比較結果決定驗證狀態。"""
    warnings: tuple[str, ...] = ()
    if comparison and comparison.domain_gaps:
        warnings = (_DOMAIN_GAP_WARNING.format(point=comparison.domain_gaps[0]),)
    numeric_support = comparison is not None and comparison.agreed >= comparison.required
    mismatch = comparison.mismatches[0] if comparison and comparison.mismatches else None

    if symbolic is False:
        return failed(method, "符號檢查證明結果不正確", warnings)
    if symbolic is True and mismatch:
        return unable(method, f"符號檢查成立，但數值檢查不一致（{mismatch}），結果互相矛盾", warnings)
    if mismatch:
        return failed(method, f"數值檢查不一致：{mismatch}", warnings)
    if symbolic is True:
        numeric_note = f"，數值檢查 {comparison.agreed} 個點一致" if numeric_support else ""
        if warnings:
            return partial(method, f"符號檢查成立{numeric_note}，但結果在部分點無定義", warnings)
        return verified(method, f"符號檢查成立{numeric_note}", warnings)
    if numeric_support:
        return partial(method, f"數值檢查 {comparison.agreed} 個點一致，但無法以符號證明", warnings)
    return unable(method, "無法以符號證明，可用的數值檢查點也不足", warnings)
