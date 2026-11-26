"""The single exception type raised by every parsing stage."""

from mathcore.schema import ErrorInfo, ErrorType


class ExpressionParseError(Exception):
    """Carries a structured ErrorInfo so callers can hand it back to the LLM."""

    def __init__(self, error: ErrorInfo) -> None:
        super().__init__(error.message)
        self.error = error


def fail(error_type: ErrorType, message: str, position: int | None = None) -> ExpressionParseError:
    """Build (not raise) a parse error, so call sites read `raise fail(...)`."""
    return ExpressionParseError(ErrorInfo(error_type=error_type, message=message, position=position))
