"""Data contracts shared by the parser, the SymPy engine and the verifier.

Every module hands these frozen models to the next one, so a problem keeps the
same shape from the moment it is parsed until the tutor explains the answer.
"""

import re
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

VARIABLE_NAME_PATTERN = r"^[A-Za-z][A-Za-z0-9]*$"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Operation(str, Enum):
    DIFFERENTIATE = "differentiate"
    IMPLICIT_DIFFERENTIATE = "implicit_differentiate"
    GRADIENT = "gradient"
    DIRECTIONAL_DERIVATIVE = "directional_derivative"
    INTEGRATE = "integrate"
    LIMIT = "limit"
    SIMPLIFY = "simplify"
    EXPAND = "expand"
    FACTOR = "factor"
    SOLVE = "solve"
    SERIES = "series"
    SUBSTITUTE = "substitute"
    EVALUATE = "evaluate"


# expression 可以是等式的運算（解方程式、由方程式求隱函數的導數）
RELATIONAL_OPERATIONS = frozenset({Operation.SOLVE, Operation.IMPLICIT_DIFFERENTIATE})


class SourceFormat(str, Enum):
    NATURAL_LANGUAGE = "natural_language"
    LATEX = "latex"
    PLAIN = "plain"
    OCR = "ocr"


class ErrorType(str, Enum):
    EMPTY_INPUT = "empty_input"
    INPUT_TOO_LONG = "input_too_long"
    INVALID_CHARACTER = "invalid_character"
    UNBALANCED_PARENTHESES = "unbalanced_parentheses"
    UNSUPPORTED_SYNTAX = "unsupported_syntax"
    PARSE_ERROR = "parse_error"
    MISSING_VARIABLE = "missing_variable"
    INCOMPLETE_PROBLEM = "incomplete_problem"
    INVALID_ARGUMENT = "invalid_argument"
    UNSUPPORTED_OPERATION = "unsupported_operation"
    UNEVALUATED_RESULT = "unevaluated_result"
    DOMAIN_ERROR = "domain_error"
    DIVISION_BY_ZERO = "division_by_zero"
    LIMIT_DOES_NOT_EXIST = "limit_does_not_exist"
    TIMEOUT = "timeout"
    COMPUTATION_ERROR = "computation_error"
    SKILL_NOT_FOUND = "skill_not_found"
    VERIFICATION_FAILED = "verification_failed"


class VerificationStatus(str, Enum):
    VERIFIED = "verified"
    PARTIALLY_VERIFIED = "partially_verified"
    UNABLE_TO_VERIFY = "unable_to_verify"
    FAILED = "failed"


class ErrorInfo(_Frozen):
    error_type: ErrorType
    message: str = Field(min_length=1)
    fallback: str | None = None
    # Character offset into the text the user (or LLM) supplied, when known.
    position: int | None = Field(default=None, ge=0)


class ParsedProblem(_Frozen):
    """What MathParser (rule-based or LLM) extracts from a question."""

    operation: Operation
    expression: str
    variables: tuple[str, ...] = ()
    conditions: tuple[str, ...] = ()
    parameters: dict[str, Any] = Field(default_factory=dict)
    source_format: SourceFormat = SourceFormat.PLAIN
    ambiguities: tuple[str, ...] = ()
    original_text: str | None = None

    @field_validator("expression")
    @classmethod
    def _expression_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("expression must not be blank")
        return value

    @field_validator("variables")
    @classmethod
    def _variables_are_identifiers(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        bad = [name for name in value if not re.match(VARIABLE_NAME_PATTERN, name)]
        if bad:
            raise ValueError(f"invalid variable names: {bad}")
        return value

    @property
    def needs_clarification(self) -> bool:
        return bool(self.ambiguities)


class VerificationResult(_Frozen):
    """Verifier 的結論：驗證狀態、使用的方法、說明與提醒。"""

    status: VerificationStatus
    method: str = Field(min_length=1)
    details: str = ""
    warnings: tuple[str, ...] = ()


class SolutionStep(_Frozen):
    """解題過程中的一步（可巢狀）。每一步的結果都由 SymPy 計算，不由 LLM 產生。

    rule：規則代號（程式用），例如 product_rule、u_substitution
    title：規則的中文名稱，例如「乘積法則」
    formula：規則的公式，例如 (uv)' = u'v + uv'
    expression / result：這一步處理的式子與得到的結果（另附 LaTeX）
    parts：規則中各部分的對應，例如 {"u": "x**2", "v": "sin(x)"}
    substeps：這一步底下的子步驟
    reason：為什麼要這樣做（給學生看的說明，可能含 \\( \\) LaTeX）
    """

    rule: str
    title: str
    formula: str = ""
    expression: str
    result: str | None = None
    expression_latex: str = ""
    result_latex: str = ""
    parts: dict[str, str] = Field(default_factory=dict)
    substeps: tuple["SolutionStep", ...] = ()
    reason: str = ""


class EngineResult(_Frozen):
    success: bool
    operation: Operation
    expression: str
    result: str | None = None
    latex: str | None = None
    error: ErrorInfo | None = None
    warnings: tuple[str, ...] = ()
    # Operation-specific extras: solution lists, one-sided limits, unsimplified forms...
    details: dict[str, Any] = Field(default_factory=dict)
    # 計算成功時附上的驗證結果（關閉驗證或計算失敗時為 None）
    verification: VerificationResult | None = None
    # 本次運算收到的參數，方便除錯與事後重新驗證
    arguments: dict[str, Any] = Field(default_factory=dict)
    # 解題步驟（目前支援微分與積分；無法產生時為空）
    steps: tuple[SolutionStep, ...] = ()

    @model_validator(mode="after")
    def _success_matches_payload(self) -> "EngineResult":
        if self.success and (self.result is None or self.error is not None):
            raise ValueError("a successful result needs `result` and no `error`")
        if not self.success and self.error is None:
            raise ValueError("a failed result needs `error`")
        return self
