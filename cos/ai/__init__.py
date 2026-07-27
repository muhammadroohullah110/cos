"""Optional AI layer.

Everything here degrades gracefully: if the `anthropic` package is missing
or no API key is configured, each entry point returns None / a no-op, and
the core product works exactly the same. AI is a bonus, never a dependency.
"""

from cos.ai.provider import AiProvider, provider_available

__all__ = ["AiProvider", "provider_available"]
