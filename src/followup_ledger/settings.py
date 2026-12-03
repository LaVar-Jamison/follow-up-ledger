"""Runtime settings, read from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
REPO_ROOT = PACKAGE_DIR.parents[1]


@dataclass
class Settings:
    db_path: str = "var/ledger.db"
    data_dir: Path = field(default_factory=lambda: REPO_ROOT / "data" / "synthetic")
    prompts_dir: Path = field(default_factory=lambda: REPO_ROOT / "prompts")
    # Fixed "today" for demos and tests (ISO date). None means the real system date.
    today: str | None = None
    # Model provider adapter used when a release names it.
    anthropic_model: str = "claude-sonnet-5-5"
    anthropic_api_key: str | None = None
    max_pages: int = 20
    max_upload_bytes: int = 5_000_000
    session_hours: int = 8
    # Run extraction inline instead of as a background task (tests, CLI).
    sync_extraction: bool = False
    # Refuse to start unless every file under data_dir matches MANIFEST.json (CT-03).
    enforce_manifest: bool = True
    cookie_secure: bool = False

    @classmethod
    def from_env(cls, **overrides) -> "Settings":
        env = os.environ
        s = cls(
            db_path=env.get("LEDGER_DB_PATH", cls.db_path),
            today=env.get("LEDGER_TODAY") or None,
            anthropic_model=env.get("LEDGER_ANTHROPIC_MODEL", cls.anthropic_model),
            anthropic_api_key=env.get("ANTHROPIC_API_KEY") or None,
            sync_extraction=env.get("LEDGER_SYNC_EXTRACTION", "0") == "1",
            enforce_manifest=env.get("LEDGER_ENFORCE_MANIFEST", "1") == "1",
            cookie_secure=env.get("LEDGER_COOKIE_SECURE", "0") == "1",
        )
        if env.get("LEDGER_DATA_DIR"):
            s.data_dir = Path(env["LEDGER_DATA_DIR"])
        for k, v in overrides.items():
            setattr(s, k, v)
        return s
