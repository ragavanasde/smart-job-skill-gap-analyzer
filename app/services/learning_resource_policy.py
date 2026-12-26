"""Pure, conservative validation for curated learning destinations.

This module never performs DNS, HTTP or provider verification.  A URL is
eligible only when its exact host/path appears in the reviewed registry below.
"""

from __future__ import annotations

import ipaddress
import posixpath
import re
import unicodedata
from urllib.parse import parse_qsl, urlsplit, urlunsplit


APPROVED_HOST_PATHS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("docs.python.org", ("/3/",)),
    ("developer.mozilla.org", ("/en-US/docs/",)),
    ("www.typescriptlang.org", ("/docs/",)),
    ("react.dev", ("/",)),
    ("go.dev", ("/doc/",)),
    ("doc.rust-lang.org", ("/book/", "/rust-by-example/")),
    ("fastapi.tiangolo.com", ("/",)),
    ("docs.docker.com", ("/get-started/",)),
    ("www.postgresql.org", ("/docs/",)),
    ("owasp.org", ("/www-project-top-ten/",)),
)
REDIRECT_OR_SEARCH_HOSTS = frozenset(
    {"google.com", "www.google.com", "youtube.com", "www.youtube.com", "bit.ly", "tinyurl.com", "t.co"}
)
SENSITIVE_QUERY_NAMES = frozenset(
    {"token", "key", "auth", "code", "secret", "password", "redirect", "next", "url", "return", "state"}
)
PERCENT_ESCAPE = re.compile(r"%[0-9a-fA-F]{2}")


def _host_rules(host: str) -> tuple[str, ...] | None:
    for allowed_host, paths in APPROVED_HOST_PATHS:
        if host == allowed_host:
            return paths
    return None


def canonical_learning_url(value: str | None) -> str | None:
    """Return a canonical approved URL, or ``None`` without network access."""

    if not isinstance(value, str) or not value:
        return None
    normalized = unicodedata.normalize("NFKC", value).strip()
    if any(ord(char) < 32 or ord(char) == 127 or char.isspace() for char in normalized):
        return None
    if PERCENT_ESCAPE.search(normalized):
        # Encoded path/query delimiters are rejected to avoid canonicalization
        # ambiguity and double-decoding surprises.
        return None
    try:
        parts = urlsplit(normalized)
        port = parts.port
    except ValueError:
        return None
    if parts.scheme.casefold() != "https" or parts.username or parts.password:
        return None
    if parts.fragment or port not in (None, 443):
        return None
    host = (parts.hostname or "").casefold().rstrip(".")
    if not host or host in REDIRECT_OR_SEARCH_HOSTS or host.startswith("www.google."):
        return None
    try:
        host = host.encode("idna").decode("ascii")
        if ipaddress.ip_address(host):
            return None
    except (ValueError, UnicodeError):
        pass
    if host == "localhost" or host.endswith((".local", ".internal", ".lan")):
        return None
    rules = _host_rules(host)
    if rules is None:
        return None
    path = parts.path or "/"
    if "\\" in path or "//" in path or any(item == ".." for item in path.split("/")):
        return None
    canonical_path = posixpath.normpath(path)
    if path.endswith("/") and not canonical_path.endswith("/"):
        canonical_path += "/"
    if not any(canonical_path == prefix.rstrip("/") or canonical_path.startswith(prefix) for prefix in rules):
        return None
    query_pairs = parse_qsl(parts.query, keep_blank_values=True, strict_parsing=True)
    if len(query_pairs) != len(set(query_pairs)):
        return None
    if any(key.casefold() in SENSITIVE_QUERY_NAMES for key, _ in query_pairs):
        return None
    # The current reviewed registry has no query parameters.  This explicit
    # empty allowlist prevents a future caller from smuggling redirects.
    if query_pairs:
        return None
    return urlunsplit(("https", host, canonical_path, "", ""))


def approved_learning_url(value: str | None) -> bool:
    return canonical_learning_url(value) is not None
