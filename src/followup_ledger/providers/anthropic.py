"""anthropic: Claude through the Anthropic Messages API.

Sends only the page-numbered document text, the opaque matter reference, the prompt
version and the output schema (CT-02). One call per attempt with a 60-second timeout;
EXT makes one retry. The HTTP transport is injectable so tests can capture the exact
request body without a network call (evidence E-06).
"""
from __future__ import annotations

import json

import httpx

from .base import ExtractionRequest, Provider, ProviderError, ProviderTimeout

API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"


class AnthropicProvider(Provider):
    name = "anthropic"
    endpoint = API_URL

    def __init__(self, api_key: str | None, model: str, transport: httpx.BaseTransport | None = None):
        self.api_key = api_key
        self.model_version = model
        self._transport = transport

    def body(self, request: ExtractionRequest) -> dict:
        numbered = "\n\n".join(
            f"=== PAGE {p['page']} ===\n" + "\n".join(f"{i:>3}| {ln}" for i, ln in enumerate(p["text"].split("\n"), 1))
            for p in request.pages)
        user = (f"Matter reference: {request.matter_ref}\n"
                f"Prompt version: {request.prompt_version}\n\n"
                f"Output JSON schema:\n{json.dumps(request.output_schema)}\n\n"
                f"Document (line numbers are for reference; quote passages without them):\n{numbered}")
        return {"model": self.model_version, "max_tokens": 4096, "temperature": 0,
                "system": request.prompt_text, "messages": [{"role": "user", "content": user}]}

    def captured_request(self, request: ExtractionRequest) -> dict:
        return {"url": API_URL, "body": self.body(request)}

    def complete(self, request: ExtractionRequest, timeout: float) -> str:
        if not self.api_key:
            raise ProviderError("no API key configured for the anthropic provider")
        headers = {"x-api-key": self.api_key, "anthropic-version": API_VERSION, "content-type": "application/json"}
        try:
            with httpx.Client(timeout=timeout, transport=self._transport) as client:
                resp = client.post(API_URL, headers=headers, json=self.body(request))
        except httpx.TimeoutException as e:
            raise ProviderTimeout("model timeout") from e
        except httpx.HTTPError as e:
            raise ProviderError(f"model error: {type(e).__name__}") from e
        if resp.status_code != 200:
            raise ProviderError(f"model error: HTTP {resp.status_code}")
        data = resp.json()
        return "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text")
