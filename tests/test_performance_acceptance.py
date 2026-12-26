import json
from pathlib import Path

import pytest

from scripts.performance_acceptance import load_scenarios, run, validate_target


def _scenario_file(tmp_path: Path) -> Path:
    path = tmp_path / "scenarios.json"
    path.write_text(
        json.dumps(
            [
                {"name": "health", "method": "GET", "path": "/health", "expected_statuses": [200]},
                {"name": "protected", "method": "GET", "path": "/catalog/occupations", "expected_statuses": [401], "requires_auth": True},
            ]
        ),
        encoding="utf-8",
    )
    return path


def test_performance_scenarios_are_bounded_and_loopback_only(tmp_path):
    scenarios = load_scenarios(_scenario_file(tmp_path))
    assert len(scenarios) == 2
    assert validate_target("http://127.0.0.1:8000", target="local").startswith("http://127.0.0.1")
    with pytest.raises(ValueError):
        validate_target("https://staging.example.test", target="local")
    with pytest.raises(ValueError):
        validate_target("https://api.razorpay.com", target="staging", staging_approval="approved")


def test_staging_target_requires_https_and_explicit_approval():
    with pytest.raises(ValueError):
        validate_target("http://staging.example.test", target="staging", staging_approval="approved")
    with pytest.raises(ValueError):
        validate_target("https://staging.example.test", target="staging", staging_approval=None)
    assert validate_target("https://staging.example.test", target="staging", staging_approval="owner-approved") == "https://staging.example.test/"


def test_performance_run_preserves_statuses_without_logging_response_bodies(capsys):
    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def read(self, _size):
            return b"sensitive body that must never be printed"

    def opener(_request, *, timeout):
        assert timeout == 1.0
        return Response()

    from scripts.performance_acceptance import Scenario

    result = run(
        base_url="http://127.0.0.1:8000/",
        target="local",
        scenarios=(Scenario("health", "GET", "/health", None, frozenset({200}), False),),
        requests=2,
        concurrency=1,
        timeout=1.0,
        authorization=None,
        opener=opener,
    )
    assert result == 0
    output = capsys.readouterr().out
    assert "performance_scenario=health" in output
    assert "sensitive body" not in output


def test_protected_scenario_fails_closed_without_authorization():
    from scripts.performance_acceptance import Scenario

    result = run(
        base_url="http://127.0.0.1:8000/",
        target="local",
        scenarios=(Scenario("protected", "GET", "/catalog", None, frozenset({200}), True),),
        requests=1,
        concurrency=1,
        timeout=1.0,
        authorization=None,
        opener=lambda *_args, **_kwargs: pytest.fail("no request should be sent"),
    )
    assert result == 1
