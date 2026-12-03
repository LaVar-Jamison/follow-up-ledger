"""Model provider adapters reached through one interface (I-05).

Only EXT calls a provider. A release names the provider; the administrator approves
the release. Registered adapters:
  local-rules   deterministic rule-based extractor, no network (default for the demo)
  anthropic     Claude through the Anthropic Messages API (needs ANTHROPIC_API_KEY)
  null          returns no candidates (used to demonstrate the release gate refusing approval)
Tests register fakes that time out or return malformed output.
"""
from __future__ import annotations

from ..errors import Invalid
from .base import ExtractionRequest, Provider, ProviderError, ProviderTimeout  # noqa: F401


class ProviderRegistry:
    def __init__(self, settings):
        self.settings = settings
        self._instances: dict[str, Provider] = {}

    def get(self, name: str) -> Provider:
        if name in self._instances:
            return self._instances[name]
        if name == "local-rules":
            from .local_rules import LocalRulesProvider
            p = LocalRulesProvider()
        elif name == "anthropic":
            from .anthropic import AnthropicProvider
            p = AnthropicProvider(api_key=self.settings.anthropic_api_key, model=self.settings.anthropic_model)
        elif name == "null":
            from .base import NullProvider
            p = NullProvider()
        else:
            raise Invalid(f"Unknown provider '{name}'.")
        self._instances[name] = p
        return p

    def register(self, name: str, provider: Provider) -> None:
        self._instances[name] = provider

    @staticmethod
    def names() -> list[str]:
        return ["local-rules", "anthropic", "null"]
