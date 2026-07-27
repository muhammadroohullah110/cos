"""LLM provider registry.

Two transport kinds cover a large field of models with minimal deps:
  * "anthropic"  -> the Anthropic SDK
  * "openai"     -> any OpenAI-compatible /chat/completions endpoint (OpenAI,
                    Gemini's compat endpoint, OpenRouter, Groq, DeepSeek,
                    Mistral, local Ollama, or any custom base URL)

Users pick a provider in Settings; each entry carries the base URL, whether a
key is required, suggested models, and a sensible default model. Model fields
are free text — the suggestions are a convenience, not a whitelist.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Provider:
    id: str
    label: str
    kind: str                       # "anthropic" | "openai"
    needs_key: bool
    default_model: str
    models: list[str] = field(default_factory=list)
    base_url: str | None = None     # None for anthropic; fixed for known openai ones
    key_hint: str = ""
    editable_base: bool = False     # "custom" lets the user set base_url
    note: str = ""


PROVIDERS: dict[str, Provider] = {
    "anthropic": Provider(
        id="anthropic", label="Anthropic (Claude)", kind="anthropic",
        needs_key=True, key_hint="sk-ant-…",
        default_model="claude-sonnet-5",
        models=["claude-opus-4-8", "claude-sonnet-5", "claude-haiku-4-5"]),
    "openai": Provider(
        id="openai", label="OpenAI (GPT)", kind="openai",
        base_url="https://api.openai.com/v1", needs_key=True, key_hint="sk-…",
        default_model="gpt-4o-mini",
        models=["gpt-4o", "gpt-4o-mini", "o3-mini", "gpt-4.1", "gpt-4.1-mini"]),
    "gemini": Provider(
        id="gemini", label="Google (Gemini)", kind="openai",
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        needs_key=True, key_hint="AIza…",
        default_model="gemini-2.0-flash",
        models=["gemini-2.0-flash", "gemini-2.0-pro", "gemini-1.5-flash", "gemini-1.5-pro"]),
    "openrouter": Provider(
        id="openrouter", label="OpenRouter (100s of models)", kind="openai",
        base_url="https://openrouter.ai/api/v1", needs_key=True, key_hint="sk-or-…",
        default_model="anthropic/claude-3.5-sonnet",
        models=["anthropic/claude-3.5-sonnet", "openai/gpt-4o-mini",
                "google/gemini-2.0-flash-001", "meta-llama/llama-3.3-70b-instruct",
                "deepseek/deepseek-chat"],
        note="One key, many models. Prefix models with the vendor."),
    "groq": Provider(
        id="groq", label="Groq (fast, free tier)", kind="openai",
        base_url="https://api.groq.com/openai/v1", needs_key=True, key_hint="gsk_…",
        default_model="llama-3.3-70b-versatile",
        models=["llama-3.3-70b-versatile", "llama-3.1-8b-instant",
                "mixtral-8x7b-32768"]),
    "deepseek": Provider(
        id="deepseek", label="DeepSeek", kind="openai",
        base_url="https://api.deepseek.com", needs_key=True, key_hint="sk-…",
        default_model="deepseek-chat",
        models=["deepseek-chat", "deepseek-reasoner"]),
    "mistral": Provider(
        id="mistral", label="Mistral", kind="openai",
        base_url="https://api.mistral.ai/v1", needs_key=True, key_hint="…",
        default_model="mistral-small-latest",
        models=["mistral-large-latest", "mistral-small-latest",
                "open-mistral-nemo"]),
    "ollama": Provider(
        id="ollama", label="Ollama (local, free, offline)", kind="openai",
        base_url="http://localhost:11434/v1", needs_key=False,
        default_model="llama3.1",
        models=["llama3.1", "qwen2.5", "mistral", "gemma2"],
        note="Runs models on your own machine. No key needed. Requires Ollama installed."),
    "custom": Provider(
        id="custom", label="Custom (OpenAI-compatible)", kind="openai",
        base_url=None, needs_key=True, editable_base=True, key_hint="your key",
        default_model="",
        note="Any endpoint that speaks the OpenAI /chat/completions API."),
}


def get_provider(provider_id: str) -> Provider | None:
    return PROVIDERS.get(provider_id)


def public_registry() -> list[dict]:
    """Serializable list for the Settings UI dropdown."""
    return [
        {"id": p.id, "label": p.label, "kind": p.kind, "needs_key": p.needs_key,
         "default_model": p.default_model, "models": p.models,
         "editable_base": p.editable_base, "base_url": p.base_url,
         "key_hint": p.key_hint, "note": p.note}
        for p in PROVIDERS.values()
    ]
