"""Unified LLM client across all registry providers.

Isolates every AI dependency behind one class. Constructing an AiProvider
never raises: if the transport can't be used (SDK missing, no key, no base
URL) `.ready` is False and callers skip AI. The rest of COS never imports
`anthropic`, `openai`, or httpx-for-LLM directly.
"""

from __future__ import annotations

import logging

import httpx

from cos.core.config import CosConfig
from cos.ai.providers import Provider, get_provider

log = logging.getLogger("cos.ai")


def provider_available() -> bool:
    """Legacy helper: is *some* AI transport usable at all? OpenAI-compatible
    providers only need httpx (always present), so this is effectively True."""
    return True


class AiProvider:
    def __init__(self, config: CosConfig):
        ai = config.ai
        self.spec: Provider | None = get_provider(ai.provider)
        self.api_key = ai.api_key
        self.model = ai.model or (self.spec.default_model if self.spec else "")
        self.base_url = ai.base_url or (self.spec.base_url if self.spec else None)
        self.ready = self._compute_ready()

    # -- readiness -----------------------------------------------------------

    def _compute_ready(self) -> bool:
        if self.spec is None or not self.model:
            return False
        if self.spec.needs_key and not self.api_key:
            return False
        if self.spec.kind == "anthropic":
            try:
                import anthropic  # noqa: F401
                return True
            except ImportError:
                log.warning("anthropic SDK not installed; install it or pick "
                            "an OpenAI-compatible provider")
                return False
        if self.spec.kind == "openai":
            return bool(self.base_url)
        return False

    # -- completion ----------------------------------------------------------

    def complete(self, system: str, prompt: str, *, max_tokens: int = 1024) -> str | None:
        """Single-shot completion. Returns text, or None on any failure —
        AI features must never break a run."""
        if not self.ready:
            return None
        try:
            if self.spec.kind == "anthropic":
                return self._complete_anthropic(system, prompt, max_tokens)
            return self._complete_openai(system, prompt, max_tokens)
        except Exception as exc:                                # noqa: BLE001
            log.warning("AI completion failed (%s): %s", self.spec.id, exc)
            return None

    def _complete_anthropic(self, system, prompt, max_tokens) -> str | None:
        import anthropic
        client = anthropic.Anthropic(api_key=self.api_key)
        resp = client.messages.create(
            model=self.model, max_tokens=max_tokens,
            system=system, messages=[{"role": "user", "content": prompt}],
        )
        return "".join(b.text for b in resp.content if b.type == "text").strip()

    def _complete_openai(self, system, prompt, max_tokens) -> str | None:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {
            "model": self.model,
            "messages": [{"role": "system", "content": system},
                         {"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.3,
        }
        url = self.base_url.rstrip("/") + "/chat/completions"
        resp = httpx.post(url, headers=headers, json=body, timeout=60.0)
        if resp.status_code == 400:
            # some models (o1/o3) reject temperature — retry without it
            body.pop("temperature", None)
            resp = httpx.post(url, headers=headers, json=body, timeout=60.0)
        resp.raise_for_status()
        data = resp.json()
        return (data["choices"][0]["message"]["content"] or "").strip()

    # -- health --------------------------------------------------------------

    def test_connection(self) -> tuple[bool, str]:
        if self.spec is None:
            return False, "Unknown provider selected."
        if self.spec.needs_key and not self.api_key:
            return False, "No API key is configured for this provider."
        if self.spec.kind == "anthropic":
            try:
                import anthropic  # noqa: F401
            except ImportError:
                return False, "The Anthropic library is not installed."
        if self.spec.kind == "openai" and not self.base_url:
            return False, "No endpoint URL is configured."
        out = self.complete("Reply with OK.", "ping", max_tokens=5)
        if out is None:
            return False, "Connection or key test failed — check the key, model, and URL."
        return True, f"Connected to {self.spec.label} ({self.model})."
