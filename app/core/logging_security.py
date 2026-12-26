import logging
import re
from typing import Any


_READINESS_TOKEN_PATH = re.compile(
    r"(/career-gps/readiness-card/)[^?\s]+",
    flags=re.IGNORECASE,
)


def redact_sensitive_request_paths(value: str) -> str:
    """Redact legacy readiness tokens before a request can be formatted."""
    return _READINESS_TOKEN_PATH.sub(r"\1[REDACTED]", value)


def _redact_argument(value: Any) -> Any:
    if isinstance(value, str):
        return redact_sensitive_request_paths(value)
    if isinstance(value, tuple):
        return tuple(_redact_argument(item) for item in value)
    if isinstance(value, dict):
        return {key: _redact_argument(item) for key, item in value.items()}
    return value


class SensitiveRequestPathFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_request_paths(record.msg)
        record.args = _redact_argument(record.args)
        return True


def configure_sensitive_logging_filters() -> None:
    path_filter = SensitiveRequestPathFilter()
    for handler in logging.getLogger().handlers:
        handler.addFilter(path_filter)
    for logger_name in ("uvicorn.access", "uvicorn.error"):
        logging.getLogger(logger_name).addFilter(path_filter)
