"""Unit tests cho catalog LLM providers."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent import llm_providers as lp
from agent.llm_providers import UnknownModelError


@pytest.fixture(autouse=True)
def _clear_catalog_cache():
    lp.clear_llm_providers_cache()
    yield
    lp.clear_llm_providers_cache()


def test_load_yaml_catalog(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    yaml_path = tmp_path / "providers.yaml"
    yaml_path.write_text(
        """
default_model: openrouter:m1
providers:
  openrouter:
    label: OpenRouter
    base_url: https://openrouter.ai/api/v1/
    credentials:
      - id: main
        api_key_env: KEY_A
        models:
          - id: m1
            label: Model One
          - id: m2
            label: Model Two
            supports_reasoning_budget: true
            suggested_reasoning_budget: 1024
            max_completion_tokens: 4096
      - id: secondary
        api_key_env: KEY_B
        models:
          - id: m3
            label: Model Three
            reasoning_effort: "none"
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(yaml_path))
    monkeypatch.setenv("KEY_A", "sk-a")
    monkeypatch.setenv("KEY_B", "sk-b")

    public = lp.list_public_models()
    ids = {m.id for m in public}
    assert ids == {"openrouter:m1", "openrouter:m2", "openrouter:m3"}
    assert lp.default_model_id() == "openrouter:m1"
    assert any(m.is_default for m in public if m.id == "openrouter:m1")
    custom = next(m for m in public if m.id == "openrouter:m2")
    assert custom.reasoning.supports_reasoning_budget
    assert custom.reasoning.suggested_reasoning_budget == 1024
    assert custom.reasoning.max_completion_tokens == 4096

    resolved = lp.resolve_model("openrouter:m3")
    assert resolved.upstream_model == "m3"
    assert resolved.base_url == "https://openrouter.ai/api/v1"
    assert resolved.api_key == "sk-b"
    assert resolved.provider_label == "OpenRouter"
    assert resolved.reasoning_effort == "none"

    defaulted = lp.resolve_model(None)
    assert defaulted.catalog_id == "openrouter:m1"
    assert defaulted.api_key == "sk-a"
    assert defaulted.reasoning_effort is None

    with pytest.raises(UnknownModelError):
        lp.resolve_model("openrouter:unknown")


def test_duplicate_model_first_credential_wins(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    yaml_path = tmp_path / "providers.yaml"
    yaml_path.write_text(
        """
default_model: openrouter:x
providers:
  openrouter:
    credentials:
      - id: first
        api_key_env: KEY_FIRST
        models:
          - id: x
            label: X
      - id: second
        api_key_env: KEY_SECOND
        models:
          - id: x
            label: X again
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(yaml_path))
    monkeypatch.setenv("KEY_FIRST", "sk-first")
    monkeypatch.setenv("KEY_SECOND", "sk-second")

    resolved = lp.resolve_model("openrouter:x")
    assert resolved.base_url == "https://openrouter.ai/api/v1"
    assert resolved.credential_id == "first"
    assert resolved.api_key == "sk-first"
    assert len(lp.list_public_models()) == 1


def test_missing_catalog_raises_configuration_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    missing = tmp_path / "nope.yaml"
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(missing))
    with pytest.raises(FileNotFoundError):
        lp.resolve_model()


@pytest.mark.parametrize(
    "provider,base_url,error",
    [
        ("openai", "https://api.openai.com/v1", "only 'openrouter'"),
        ("openrouter", "https://api.openai.com/v1", "base_url must be"),
    ],
)
def test_catalog_requires_openrouter(tmp_path, monkeypatch, provider, base_url, error):
    path = tmp_path / "providers.yaml"
    path.write_text(
        f"""
providers:
  {provider}:
    base_url: {base_url}
    credentials:
      - id: default
        api_key_env: OPENROUTER_API_KEY
        models:
          - id: m1
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("LLM_PROVIDERS_FILE", str(path))
    with pytest.raises(ValueError, match=error):
        lp.list_public_models()
