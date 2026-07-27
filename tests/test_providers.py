"""Tests for the multi-provider LLM layer."""

import httpx
import pytest

from cos.core.config import load_config
from cos.ai.provider import AiProvider
from cos.ai.providers import PROVIDERS, get_provider, public_registry


def test_registry_has_many_providers():
    assert len(PROVIDERS) >= 8
    for p in PROVIDERS.values():
        assert p.kind in ("anthropic", "openai")
        assert p.default_model is not None


def test_public_registry_is_serializable():
    reg = public_registry()
    ids = {p["id"] for p in reg}
    assert {"anthropic", "openai", "gemini", "ollama", "custom"} <= ids


# -- readiness rules --------------------------------------------------------

def test_not_ready_without_key_for_keyed_provider():
    cfg = load_config({"ai": {"provider": "openai", "api_key": None}})
    assert AiProvider(cfg).ready is False


def test_openai_ready_with_key():
    cfg = load_config({"ai": {"provider": "groq", "api_key": "gsk_x"}})
    p = AiProvider(cfg)
    assert p.ready is True
    assert p.base_url == get_provider("groq").base_url
    assert p.model == get_provider("groq").default_model    # default fills in


def test_ollama_ready_without_key():
    cfg = load_config({"ai": {"provider": "ollama"}})
    assert AiProvider(cfg).ready is True                     # keyless


def test_custom_needs_base_url():
    no_base = load_config({"ai": {"provider": "custom", "api_key": "k"}})
    assert AiProvider(no_base).ready is False
    with_base = load_config({"ai": {"provider": "custom", "api_key": "k",
                                    "base_url": "https://api.example/v1",
                                    "model": "my-model"}})
    assert AiProvider(with_base).ready is True


# -- openai-compatible completion (mocked HTTP) -----------------------------

def test_openai_completion_parses_choice(monkeypatch):
    def fake_post(url, headers=None, json=None, timeout=None):
        assert url.endswith("/chat/completions")
        assert headers["Authorization"] == "Bearer gsk_x"
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "hello world"}}]},
            request=httpx.Request("POST", url))

    monkeypatch.setattr("cos.ai.provider.httpx.post", fake_post)
    cfg = load_config({"ai": {"provider": "groq", "api_key": "gsk_x"}})
    out = AiProvider(cfg).complete("sys", "hi")
    assert out == "hello world"


def test_openai_completion_retries_without_temperature(monkeypatch):
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        if "temperature" in json:
            return httpx.Response(400, json={"error": "no temp"},
                                  request=httpx.Request("POST", url))
        return httpx.Response(
            200, json={"choices": [{"message": {"content": "ok"}}]},
            request=httpx.Request("POST", url))

    monkeypatch.setattr("cos.ai.provider.httpx.post", fake_post)
    cfg = load_config({"ai": {"provider": "deepseek", "api_key": "sk-x"}})
    out = AiProvider(cfg).complete("sys", "hi")
    assert out == "ok"
    assert len(calls) == 2                                   # retried once


def test_completion_returns_none_on_error(monkeypatch):
    def boom(*a, **k):
        raise httpx.ConnectError("down")
    monkeypatch.setattr("cos.ai.provider.httpx.post", boom)
    cfg = load_config({"ai": {"provider": "openai", "api_key": "sk"}})
    assert AiProvider(cfg).complete("s", "p") is None        # never raises
