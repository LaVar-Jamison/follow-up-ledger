"""Provider interface (I-05): page-numbered text, opaque matter ref, prompt version, schema in;
raw text out. EXT validates whatever comes back; a provider is never trusted."""
from __future__ import annotations

import json
from dataclasses import dataclass, field


class ProviderError(Exception):
    """The provider call failed. EXT records the run as FAILED with reason 'model error'."""


class ProviderTimeout(ProviderError):
    """The provider did not answer in time. EXT records 'model timeout'."""


@dataclass
class ExtractionRequest:
    run_id: str
    matter_ref: str                 # opaque reference, never the matter id or client record (CT-02)
    prompt_version: str
    prompt_text: str
    pages: list[dict]               # [{"page": 1, "text": "..."}]
    output_schema: dict = field(default_factory=dict)

    def payload(self) -> dict:
        """Exactly the fields that leave the boundary (NFR-06, NFR-10)."""
        return {"matter_ref": self.matter_ref, "prompt_version": self.prompt_version,
                "pages": self.pages, "output_schema": self.output_schema}


class Provider:
    name = "base"
    model_version = "base"
    endpoint = "none"

    def complete(self, request: ExtractionRequest, timeout: float) -> str:  # pragma: no cover - interface
        raise NotImplementedError

    def captured_request(self, request: ExtractionRequest) -> dict:
        """What this adapter sends, for the model request log (E-06)."""
        return request.payload()


class NullProvider(Provider):
    name = "null"
    model_version = "null-0"
    endpoint = "local://null"

    def complete(self, request: ExtractionRequest, timeout: float) -> str:
        return json.dumps({"candidates": []})
