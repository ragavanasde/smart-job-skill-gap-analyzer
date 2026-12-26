from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Protocol
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from app.core.config import settings


MAX_PROVIDER_PAYLOAD_BYTES = 2_000_000
MAX_PROVIDER_JOBS = 1_000
MAX_DESCRIPTION_LENGTH = 500_000
GREENHOUSE_LISTING_HOSTS = frozenset(
    {"boards.greenhouse.io", "job-boards.greenhouse.io"}
)
_TRACKING_PARAMETERS = frozenset({"gclid", "fbclid", "mc_cid", "mc_eid"})
_SENSITIVE_QUERY_MARKERS = frozenset(
    {"api_key", "apikey", "authorization", "password", "secret", "signature", "token"}
)
_APPROVED_SOURCE_STATES = frozenset(
    {"APPROVED", "LEGACY_APPROVED", "TEST_APPROVED"}
)
_CONTROL_CHARACTERS = re.compile(r"[\x00-\x1f\x7f]")


class JobProviderError(RuntimeError):
    """A secret-safe provider boundary failure."""

    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


class JobProviderConfigurationError(JobProviderError):
    pass


class JobProviderPayloadError(JobProviderError):
    pass


@dataclass(frozen=True, slots=True)
class NormalizedJobObservation:
    source_key: str
    external_job_id: str
    title: str
    company: str
    location: str
    department: str | None
    employment_type: str | None
    description: str
    canonical_url: str
    source_posted_at: datetime | None
    source_updated_at: datetime | None
    weak_fingerprint: str
    source_status: str = "ACTIVE"


@dataclass(frozen=True, slots=True)
class JobProviderBatch:
    source_key: str
    scope_key: str
    attribution_url: str
    observations: tuple[NormalizedJobObservation, ...]
    is_complete: bool
    next_cursor: str | None = None


class JobProviderAdapter(Protocol):
    source_key: str

    def fetch(self, company: object, source: object) -> JobProviderBatch: ...

    def close(self) -> None: ...


def normalized_job_url(value: str) -> str:
    parsed = urlsplit(value.strip())
    query = [
        (key, item)
        for key, item in parse_qsl(parsed.query, keep_blank_values=True)
        if not (
            key.casefold().startswith("utm_")
            or key.casefold() in _TRACKING_PARAMETERS
        )
    ]
    return urlunsplit(
        (
            parsed.scheme.casefold(),
            (parsed.hostname or "").casefold()
            + (f":{parsed.port}" if parsed.port not in (None, 443) else ""),
            parsed.path or "/",
            urlencode(query, doseq=True),
            "",
        )
    )


def validate_https_url(
    value: object,
    *,
    allowed_hosts: set[str] | frozenset[str],
    field: str,
    allow_query: bool = True,
) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise JobProviderPayloadError("invalid_url", f"Provider {field} is invalid")
    if _CONTROL_CHARACTERS.search(value):
        raise JobProviderPayloadError("invalid_url", f"Provider {field} is invalid")
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError:
        raise JobProviderPayloadError(
            "invalid_url", f"Provider {field} is invalid"
        ) from None
    host = (parsed.hostname or "").casefold().rstrip(".")
    approved = {item.casefold().rstrip(".") for item in allowed_hosts}
    query_keys = {key.casefold() for key, _ in parse_qsl(parsed.query)}
    if (
        parsed.scheme.casefold() != "https"
        or not host
        or host not in approved
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or (not allow_query and parsed.query)
        or any(
            marker in key
            for key in query_keys
            for marker in _SENSITIVE_QUERY_MARKERS
        )
    ):
        raise JobProviderPayloadError("invalid_url", f"Provider {field} is invalid")
    return normalized_job_url(value)


def validate_attribution_url(value: object) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 500:
        raise JobProviderConfigurationError(
            "invalid_attribution", "Provider attribution is invalid"
        )
    if _CONTROL_CHARACTERS.search(value):
        raise JobProviderConfigurationError(
            "invalid_attribution", "Provider attribution is invalid"
        )
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError:
        raise JobProviderConfigurationError(
            "invalid_attribution", "Provider attribution is invalid"
        ) from None
    if (
        parsed.scheme.casefold() != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
    ):
        raise JobProviderConfigurationError(
            "invalid_attribution", "Provider attribution is invalid"
        )
    return normalized_job_url(value)


def parse_provider_timestamp(value: object, *, field: str) -> datetime | None:
    if value in (None, ""):
        return None
    if not isinstance(value, str) or len(value) > 64:
        raise JobProviderPayloadError(
            "invalid_timestamp", f"Provider {field} is invalid"
        )
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise JobProviderPayloadError(
            "invalid_timestamp", f"Provider {field} is invalid"
        ) from None
    if parsed.tzinfo is None:
        raise JobProviderPayloadError(
            "invalid_timestamp", f"Provider {field} is invalid"
        )
    return parsed


def bounded_text(
    value: object,
    *,
    field: str,
    maximum: int,
    required: bool = False,
) -> str:
    if value is None:
        normalized = ""
    elif isinstance(value, str):
        normalized = " ".join(value.split()) if field != "description" else value
    else:
        raise JobProviderPayloadError(
            "invalid_field", f"Provider {field} is invalid"
        )
    if len(normalized) > maximum or (required and not normalized):
        raise JobProviderPayloadError(
            "invalid_field", f"Provider {field} is invalid"
        )
    return normalized


def weak_job_fingerprint(*, company: str, title: str, location: str) -> str:
    material = "|".join(
        " ".join(item.casefold().split()) for item in (company, title, location)
    )
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class GreenhouseJobAdapter:
    source_key = "greenhouse"

    def __init__(self, client: object):
        self.client = client

    def fetch(self, company: object, source: object) -> JobProviderBatch:
        self._validate_source(source)
        attribution_url = validate_attribution_url(
            getattr(source, "attribution_url", None)
        )
        career_url = validate_https_url(
            getattr(company, "career_url", None),
            allowed_hosts={
                (urlsplit(str(getattr(company, "career_url", ""))).hostname or "")
            },
            field="career URL",
            allow_query=False,
        )
        career_host = (urlsplit(career_url).hostname or "").casefold()
        raw = self.client.fetch_jobs(getattr(company, "greenhouse_token", ""))
        if not isinstance(raw, Mapping):
            raise JobProviderPayloadError(
                "malformed_payload", "Provider response is malformed"
            )
        try:
            payload_size = len(
                json.dumps(raw, ensure_ascii=False, separators=(",", ":")).encode(
                    "utf-8"
                )
            )
        except (TypeError, ValueError):
            raise JobProviderPayloadError(
                "malformed_payload", "Provider response is malformed"
            ) from None
        jobs = raw.get("jobs")
        if (
            payload_size > MAX_PROVIDER_PAYLOAD_BYTES
            or not isinstance(jobs, list)
            or len(jobs) > MAX_PROVIDER_JOBS
        ):
            raise JobProviderPayloadError(
                "payload_bounds", "Provider response exceeds approved bounds"
            )

        allowed_hosts = set(GREENHOUSE_LISTING_HOSTS)
        allowed_hosts.add(career_host)
        observations: dict[str, NormalizedJobObservation] = {}
        for item in jobs:
            observation = self._normalize_item(
                item,
                company_name=getattr(company, "name", ""),
                allowed_hosts=allowed_hosts,
            )
            prior = observations.get(observation.external_job_id)
            if prior is not None and prior != observation:
                raise JobProviderPayloadError(
                    "ambiguous_identity",
                    "Provider response contains conflicting source identities",
                )
            observations[observation.external_job_id] = observation

        return JobProviderBatch(
            source_key=self.source_key,
            scope_key=bounded_text(
                getattr(company, "name", None),
                field="scope",
                maximum=255,
                required=True,
            ),
            attribution_url=attribution_url,
            observations=tuple(observations.values()),
            is_complete=True,
        )

    def close(self) -> None:
        self.client.close()

    def _validate_source(self, source: object) -> None:
        if settings.ENVIRONMENT.strip().casefold() == "production":
            raise JobProviderConfigurationError(
                "production_source_disabled",
                "Provider source activation is not approved for production",
            )
        if (
            getattr(source, "source_key", None) != self.source_key
            or getattr(source, "adapter_kind", None) != self.source_key
            or not getattr(source, "enabled", False)
            or getattr(source, "authorization_status", None)
            not in _APPROVED_SOURCE_STATES
        ):
            raise JobProviderConfigurationError(
                "source_unavailable", "Provider source is unavailable"
            )
        validate_https_url(
            f"https://{getattr(source, 'allowed_host', '')}/",
            allowed_hosts={"boards-api.greenhouse.io"},
            field="API host",
            allow_query=False,
        )

    def _normalize_item(
        self,
        item: object,
        *,
        company_name: object,
        allowed_hosts: set[str],
    ) -> NormalizedJobObservation:
        if not isinstance(item, Mapping):
            raise JobProviderPayloadError(
                "malformed_payload", "Provider response is malformed"
            )
        company = bounded_text(
            company_name, field="company", maximum=255, required=True
        )
        title = bounded_text(
            item.get("title"), field="title", maximum=255, required=True
        )
        location_data = item.get("location") or {}
        if not isinstance(location_data, Mapping):
            raise JobProviderPayloadError(
                "invalid_field", "Provider location is invalid"
            )
        location = bounded_text(
            location_data.get("name") or "Unknown",
            field="location",
            maximum=255,
            required=True,
        )
        canonical_url = validate_https_url(
            item.get("absolute_url"),
            allowed_hosts=allowed_hosts,
            field="job URL",
        )
        external_value = item.get("id")
        if external_value in (None, ""):
            material = "|".join(
                (company.casefold(), canonical_url, title.casefold())
            )
            external_job_id = (
                f"fallback:{hashlib.sha256(material.encode()).hexdigest()[:48]}"
            )
        elif isinstance(external_value, (str, int)):
            external_job_id = str(external_value).strip()
        else:
            raise JobProviderPayloadError(
                "invalid_identity", "Provider identity is invalid"
            )
        if not external_job_id or len(external_job_id) > 255:
            raise JobProviderPayloadError(
                "invalid_identity", "Provider identity is invalid"
            )

        departments = item.get("departments") or []
        if not isinstance(departments, list):
            raise JobProviderPayloadError(
                "invalid_field", "Provider departments are invalid"
            )
        department = ", ".join(
            bounded_text(
                row.get("name"), field="department", maximum=255
            )
            for row in departments
            if isinstance(row, Mapping) and row.get("name")
        )[:255] or None
        metadata = item.get("metadata") or []
        employment_type = None
        if isinstance(metadata, list):
            for row in metadata:
                if (
                    isinstance(row, Mapping)
                    and "employment" in str(row.get("name", "")).casefold()
                ):
                    employment_type = bounded_text(
                        row.get("value"),
                        field="employment type",
                        maximum=100,
                    ) or None
                    break
        elif metadata:
            raise JobProviderPayloadError(
                "invalid_field", "Provider metadata is invalid"
            )

        posted_at = parse_provider_timestamp(
            item.get("first_published"), field="posted timestamp"
        )
        updated_at = parse_provider_timestamp(
            item.get("updated_at"), field="updated timestamp"
        )
        if (
            posted_at is not None
            and updated_at is not None
            and updated_at < posted_at
        ):
            raise JobProviderPayloadError(
                "invalid_timestamp", "Provider timestamps are inconsistent"
            )

        return NormalizedJobObservation(
            source_key=self.source_key,
            external_job_id=external_job_id,
            title=title,
            company=company,
            location=location,
            department=department,
            employment_type=employment_type,
            description=bounded_text(
                item.get("content"),
                field="description",
                maximum=MAX_DESCRIPTION_LENGTH,
            ),
            canonical_url=canonical_url,
            source_posted_at=posted_at,
            source_updated_at=updated_at,
            weak_fingerprint=weak_job_fingerprint(
                company=company, title=title, location=location
            ),
            source_status="ACTIVE",
        )


def safe_log_value(value: object) -> str:
    return _CONTROL_CHARACTERS.sub("?", str(value))[:150]
