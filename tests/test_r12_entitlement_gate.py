"""Executable, database-independent checks for the R12 server gate.

The disposable PostgreSQL suite covers persisted entitlement states.  These
tests cover the gate's decision boundary itself so a future premium consumer
cannot accidentally trust a client/UI flag or treat an ambiguous state as
authorized.
"""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException


def test_feature_gate_requires_active_entitlement_and_server_feature(monkeypatch):
    from app.services import subscription_service as service

    user = SimpleNamespace(id=101)
    monkeypatch.setattr(
        service,
        "candidate_entitlement",
        lambda db, actor: SimpleNamespace(state="ACTIVE", features=["PREMIUM_HISTORY_VIEW"]),
    )
    assert service.entitlement_allows_feature(None, user, "premium_history_view") is True

    monkeypatch.setattr(
        service,
        "candidate_entitlement",
        lambda db, actor: SimpleNamespace(state="RECONCILIATION_REQUIRED", features=["PREMIUM_HISTORY_VIEW"]),
    )
    assert service.entitlement_allows_feature(None, user, "PREMIUM_HISTORY_VIEW") is False
    with pytest.raises(HTTPException) as error:
        service.require_entitled_feature(None, user, "PREMIUM_HISTORY_VIEW")
    assert error.value.status_code == 403


def test_feature_gate_resolves_employer_tenant_from_server_context(monkeypatch):
    from app.services import subscription_service as service

    user = SimpleNamespace(id=202)
    organization_id = uuid4()
    observed = {}

    def resolve(db, actor, requested_organization):
        observed["actor"] = actor
        observed["organization"] = requested_organization
        return SimpleNamespace(state="CANCEL_AT_PERIOD_END", features=["PREMIUM_OPERATIONAL_SUMMARIES"])

    monkeypatch.setattr(service, "organization_entitlement", resolve)
    assert service.entitlement_allows_feature(
        None, user, "PREMIUM_OPERATIONAL_SUMMARIES", organization_public_id=organization_id
    ) is True
    assert observed == {"actor": user, "organization": organization_id}


def test_feature_gate_rejects_empty_or_malformed_feature_keys(monkeypatch):
    from app.services import subscription_service as service

    monkeypatch.setattr(
        service,
        "candidate_entitlement",
        lambda db, actor: SimpleNamespace(state="ACTIVE", features=["PREMIUM_HISTORY_VIEW"]),
    )
    user = SimpleNamespace(id=303)
    assert service.entitlement_allows_feature(None, user, " ") is False
    assert service.entitlement_allows_feature(None, user, "x" * 81) is False
