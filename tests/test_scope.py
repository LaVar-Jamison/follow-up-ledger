"""E-12 Scope review (FR-17, NFR-09, CT-13, CT-16): no outbound messaging, model egress only
through the provider adapter, no legal-judgment features, and the full scenario run works
with every network connection blocked."""
import re
import socket

import pytest

from followup_ledger import scenarios
from followup_ledger.settings import REPO_ROOT

SRC = REPO_ROOT / "src" / "followup_ledger"
MESSAGING = re.compile(r"\b(smtplib|email\.mime|twilio|sendgrid|slack_sdk|mailgun|boto3|imaplib|poplib)\b")
NETWORK = re.compile(r"^\s*(import|from)\s+(httpx|requests|urllib\.request|aiohttp|socket|http\.client)\b", re.M)


def py_files():
    return [p for p in SRC.rglob("*.py")]


def test_no_messaging_library_in_dependencies_or_code():
    deps = (REPO_ROOT / "pyproject.toml").read_text()
    assert not MESSAGING.search(deps)
    for p in py_files():
        assert not MESSAGING.search(p.read_text()), p


def test_only_the_provider_adapter_opens_network_connections():
    users = {p.relative_to(SRC).as_posix() for p in py_files() if NETWORK.search(p.read_text())}
    assert users == {"providers/anthropic.py"}


def test_no_feature_states_liability_value_or_advice():
    banned = re.compile(r"(case value|claim is valid|recommend(ed)? (settle|action)|liability assessment|you should settle)", re.I)
    for p in list((SRC / "web" / "templates").glob("*.html")) + py_files():
        assert not banned.search(p.read_text()), p


def test_prompt_states_the_boundaries():
    prompt = (REPO_ROOT / "prompts" / "extract-v1.md").read_text()
    for phrase in ("Do not assess liability", "Do not recommend any legal", "Do not draft any message",
                   "copied word for word", "never confirm"):
        assert phrase.lower() in prompt.lower(), phrase


def test_full_scenario_run_with_network_blocked(ledger, monkeypatch):
    def blocked(*a, **k):
        raise AssertionError("network egress attempted")

    monkeypatch.setattr(socket.socket, "connect", blocked)
    monkeypatch.setattr(socket, "create_connection", blocked)
    assert all(r.passed for r in scenarios.run_all(ledger))


def test_manifest_matches_synthetic_files():
    from followup_ledger.seed import verify_manifest
    assert verify_manifest(REPO_ROOT / "data" / "synthetic")["ok"]


def test_manifest_detects_a_foreign_file(tmp_path):
    import shutil

    from followup_ledger.seed import ManifestError, require_manifest
    d = tmp_path / "synthetic"
    shutil.copytree(REPO_ROOT / "data" / "synthetic", d)
    (d / "eval" / "real-client.txt").write_text("not synthetic")
    with pytest.raises(ManifestError):
        require_manifest(d)
