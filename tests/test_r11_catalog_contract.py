from __future__ import annotations

from pathlib import Path

from app.db.migrations import MIGRATION_OWNED_TABLES
from app.db.migrations.runner import MIGRATIONS
from app.db.migrations.versions import v20261219_01_learning_catalog_credentials as migration
from app.roadmap.resource_library import get_resources
from app.services.learning_resource_policy import canonical_learning_url


def test_r111_url_policy_is_exact_and_fail_closed():
    assert canonical_learning_url("https://docs.python.org/3/tutorial/") == (
        "https://docs.python.org/3/tutorial/"
    )
    for unsafe in (
        "http://docs.python.org/3/",
        "https://user:pass@docs.python.org/3/",
        "https://127.0.0.1/3/",
        "https://docs.python.org/3/%2Fprivate",
        "https://docs.python.org/3/?token=secret",
        "https://www.google.com/search?q=python",
        "https://docs.python.org/other/",
        "https://docs.python.org/3/../private",
    ):
        assert canonical_learning_url(unsafe) is None


def test_legacy_roadmap_fallback_and_unsafe_static_links_do_not_escape():
    assert get_resources("unknown-r11-skill") == []
    assert all(item["url"].startswith("https://") for item in get_resources("distributed_systems"))


def test_r111_manifest_and_ownership_are_additive_only():
    boundary = MIGRATIONS.index(migration)
    assert boundary == 16
    assert len(MIGRATIONS) >= boundary + 1
    assert MIGRATIONS[boundary] is migration
    assert set(migration._TABLES) <= MIGRATION_OWNED_TABLES
    assert all(
        item.VERSION != migration.VERSION or index == boundary
        for index, item in enumerate(MIGRATIONS)
    )


def test_r111_migration_contains_owner_bound_evidence_and_no_failed_status():
    source = Path(migration.__file__).read_text(encoding="utf-8")
    assert "FOREIGN KEY (credential_id, user_id)" in source
    assert "FOREIGN KEY (supersedes_id, user_id)" in source
    assert "uq_r111_credential_idempotency_actor_key" in source
    assert "ck_r111_learning_resources_provider_key" in source
    assert "ck_r111_learning_resources_provider_external_key" in source
    assert "ck_r111_credential_events_initial" in source
    assert "ck_r111_credentials_supersedes_not_self" in source
    assert "FAILED" not in source
    assert "ISSUER_CONFIRMED" not in source
    assert "event history is not continuous" in source


def test_r113_credential_api_is_candidate_scoped_and_manual_review_is_bounded():
    from app.main import app

    paths = app.openapi()["paths"]
    assert set(paths["/credentials"]) == {"get", "post"}
    assert set(paths["/credentials/{public_id}"]) == {"get", "patch"}
    assert set(paths["/admin/credentials/{public_id}/review"]) == {"post"}
    assert set(paths["/admin/credentials/{public_id}/lifecycle"]) == {"post"}
    assert "/credentials/{user_id}" not in paths
    assert "CredentialReviewDecision" in app.openapi()["components"]["schemas"]
