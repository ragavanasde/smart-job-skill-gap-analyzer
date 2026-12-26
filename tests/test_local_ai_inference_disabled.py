import builtins
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services.llm_scoring_service import LLMScoringService
from app.services.semantic_skill_matcher import SemanticSkillMatcher
from app.services.skill_gap_service import SkillGapService


FORBIDDEN_IMPORT_ROOTS = {"sentence_transformers", "transformers", "torch", "tensorflow", "ollama", "google"}


def _settings_values(**overrides):
    values = {
        "DATABASE_URL": "postgresql://unused/test",
        "JWT_SECRET_KEY": "test-secret",
        "FRONTEND_URL": "http://localhost:5173",
        "BACKEND_URL": "http://localhost:8000",
        "CORS_ORIGINS": "http://localhost:5173",
        "AUTH_SESSION_SECURITY_ENABLED": False,
    }
    values.update(overrides)
    return values


@pytest.mark.parametrize("field", ["LOCAL_AI_INFERENCE_ENABLED", "EXTERNAL_AI_INFERENCE_ENABLED"])
def test_ai_inference_configuration_rejects_activation(field):
    with pytest.raises(ValidationError):
        Settings(**_settings_values(**{field: True}), _env_file=None)


def test_model_and_provider_packages_are_not_runtime_dependencies():
    requirements = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8").casefold()
    assert "sentence-transformers" not in requirements
    assert "google-generativeai" not in requirements


def test_disabled_ai_paths_do_not_import_model_or_provider_sdks(monkeypatch):
    imported = []
    original_import = builtins.__import__

    def guarded_import(name, *args, **kwargs):
        if name.split(".", 1)[0] in FORBIDDEN_IMPORT_ROOTS:
            imported.append(name)
            raise AssertionError(f"forbidden AI import attempted: {name}")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", guarded_import)

    matcher = SemanticSkillMatcher()
    assert matcher.available is False
    assert matcher.find_semantic_matches(["Python"], ["Docker"]) == ([], ["Docker"])

    scorer = LLMScoringService()
    score, feedback = scorer.score_answer(
        "What is dependency injection?",
        "Dependency injection supplies dependencies from outside a component for clearer testing.",
    )
    assert scorer.available is False
    assert 0 <= score <= 100
    assert feedback
    assert imported == []


def test_deterministic_alias_matching_remains_available():
    result = SkillGapService().analyze(["JS"], ["JavaScript", "Docker"])

    assert result["matched_skills"] == ["JavaScript"]
    assert result["missing_skills"] == ["Docker"]
    assert result["semantic_matches"] == []
    assert result["match_method"] == "exact"
    assert "deterministic exact and approved-alias matching" in result["explanations"]["semantic"]
