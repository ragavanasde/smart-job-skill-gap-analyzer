"""Fail-closed client for the trusted-code-only local development runner.

This module deliberately contains no code execution primitives. The runner
is known to lack genuine isolation and must never receive untrusted code.
"""

import ast
import json
import re
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from app.core.config import settings

SUPPORTED_LANGUAGES = {"python", "java", "javascript", "cpp"}
EXECUTION_UNAVAILABLE_STATUS = "RUNNER_UNAVAILABLE"
EXECUTION_UNAVAILABLE_MESSAGE = "Code execution is unavailable in this environment."


class _RejectRedirects(HTTPRedirectHandler):
    """Never forward runner credentials to a redirected destination."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001, ANN201
        return None


class ExecutionService:
    @staticmethod
    def _configuration_available() -> bool:
        return settings.execution_configuration_status().available

    @staticmethod
    def _unavailable() -> dict:
        return ExecutionService._failure(EXECUTION_UNAVAILABLE_STATUS, EXECUTION_UNAVAILABLE_MESSAGE)

    @staticmethod
    def _open(request: Request):
        return build_opener(ProxyHandler({}), _RejectRedirects()).open(
            request,
            timeout=settings.EXECUTION_SERVICE_TIMEOUT_SECONDS,
        )

    def health(self) -> dict:
        if not self._configuration_available():
            return {**self._unavailable(), "available": False}
        request = Request(settings.EXECUTION_SERVICE_URL.rstrip("/") + "/health", headers=self._headers(), method="GET")
        try:
            with self._open(request) as response:
                result = json.loads(response.read().decode("utf-8"))
                if isinstance(result, dict) and result.get("status") in {"ok", "degraded"}:
                    return {
                        "status": result["status"],
                        "available": True,
                        "message": "Code execution is available for trusted local development code.",
                        "runtimes": result.get("runtimes", {}),
                    }
        except (HTTPError, URLError, TimeoutError, OSError, ValueError):
            pass
        return {**self._unavailable(), "available": False}

    def execute(self, *, code: str, language: str, public_tests: list, hidden_tests: list, custom_input: str | None, include_hidden: bool, function_signature: str | None = None) -> dict:
        if not self._configuration_available():
            return self._unavailable()
        if language not in SUPPORTED_LANGUAGES:
            return self._failure("INVALID_REQUEST", "Select Python, Java, JavaScript, or C++.")
        if not code.strip():
            return self._failure("INVALID_REQUEST", "Add a solution before running tests.")
        contract_error = self.validate_function_contract(code, language, function_signature)
        if contract_error:
            return self._failure("INVALID_REQUEST", contract_error)
        payload = {"language": language, "code": code, "tests": public_tests, "custom_input": custom_input, "function_signature": function_signature}
        if include_hidden:
            payload["hidden_tests"] = hidden_tests
        headers = self._headers()
        request = Request(settings.EXECUTION_SERVICE_URL.rstrip("/") + "/execute", data=json.dumps(payload).encode(), headers=headers, method="POST")
        try:
            with self._open(request) as response:
                result = json.loads(response.read().decode("utf-8"))
        except (HTTPError, URLError, TimeoutError, OSError, ValueError):
            return self._unavailable()
        if not isinstance(result, dict):
            return self._unavailable()
        return self._normalize(result)

    @staticmethod
    def validate_function_contract(code: str, language: str, function_signature: str | None) -> str | None:
        """Validate only the declared Python function name; never execute code."""
        if language != "python" or not function_signature:
            return None
        match = re.match(r"\s*([A-Za-z_]\w*)\s*\(", function_signature)
        if not match:
            return None
        expected_name = match.group(1)
        try:
            tree = ast.parse(code)
        except SyntaxError:
            return None
        declared_names = {node.name for node in tree.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))}
        if expected_name not in declared_names:
            return f"Define the required function `{expected_name}` from the starter template."
        return None

    @staticmethod
    def _headers() -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if settings.EXECUTION_SERVICE_TOKEN:
            headers["Authorization"] = f"Bearer {settings.EXECUTION_SERVICE_TOKEN}"
        return headers

    @staticmethod
    def _failure(status: str, message: str) -> dict:
        return {"status": status, "message": message, "runtime_ms": None, "passed_tests": 0, "failed_tests": 0, "total_tests": 0, "output": "", "error": message}

    @staticmethod
    def _normalize(result: dict) -> dict:
        allowed = {"status", "message", "runtime_ms", "memory_mb", "passed_tests", "failed_tests", "total_tests", "output", "stdout", "stderr", "error", "compilation_error"}
        clean = {key: result.get(key) for key in allowed if key in result}
        status = clean.get("status")
        valid_statuses = {
            "ACCEPTED",
            "WRONG_ANSWER",
            "TIME_LIMIT_EXCEEDED",
            "COMPILATION_ERROR",
            "RUNTIME_ERROR",
            "INVALID_REQUEST",
        }
        if status not in valid_statuses:
            return ExecutionService._unavailable()
        clean.setdefault("message", "Execution completed.")
        try:
            for key in ("passed_tests", "failed_tests", "total_tests"):
                clean[key] = max(0, int(clean.get(key) or 0))
        except (TypeError, ValueError, OverflowError):
            return ExecutionService._unavailable()
        return clean


execution_service = ExecutionService()
