import re

import httpx

from app.services.job_provider import JobProviderError, MAX_PROVIDER_PAYLOAD_BYTES


class GreenhouseBoardUnavailableError(JobProviderError):
    """A board token is no longer valid or its board is unavailable."""

    def __init__(self):
        super().__init__(
            "board_unavailable",
            "Greenhouse board is invalid or unavailable",
            retryable=False,
        )


class GreenhouseClient:
    BASE_URL = "https://boards-api.greenhouse.io/v1/boards"

    def __init__(self):
        self.client = httpx.Client(timeout=30, follow_redirects=False)

    def fetch_jobs(self, board_token: str):
        if not isinstance(board_token, str) or not re.fullmatch(
            r"[A-Za-z0-9_-]{1,100}", board_token
        ):
            raise JobProviderError(
                "invalid_configuration", "Greenhouse board configuration is invalid"
            )
        url = f"{self.BASE_URL}/{board_token}/jobs?content=true"

        try:
            response = self.client.get(url)
        except httpx.TimeoutException:
            raise JobProviderError(
                "provider_timeout", "Greenhouse provider request timed out", retryable=True
            ) from None
        except httpx.RequestError:
            raise JobProviderError(
                "provider_unavailable",
                "Greenhouse provider request failed",
                retryable=True,
            ) from None

        if response.status_code == 404:
            raise GreenhouseBoardUnavailableError()
        if 300 <= response.status_code < 400:
            raise JobProviderError(
                "provider_redirect", "Greenhouse provider redirect was rejected"
            )
        if response.status_code >= 400:
            raise JobProviderError(
                "provider_http_error",
                "Greenhouse provider request failed",
                retryable=response.status_code >= 500,
            )
        if len(response.content) > MAX_PROVIDER_PAYLOAD_BYTES:
            raise JobProviderError(
                "payload_bounds", "Greenhouse provider response is too large"
            )
        try:
            return response.json()
        except ValueError:
            raise JobProviderError(
                "malformed_payload", "Greenhouse provider response is malformed"
            ) from None

    def close(self):
        self.client.close()
