"""Build a ready-to-demo ledger: seed data plus an evaluated, administrator-approved
local-rules release. The approval is recorded under the administrator account, as
it would be if the administrator clicked Approve in the console."""
from __future__ import annotations

from . import acc, cfg, seed
from .core import Ledger
from .settings import Settings


def build(settings: Settings, password: str | None = None, approve_release: bool = True) -> tuple[Ledger, dict, dict | None]:
    ledger = Ledger(settings)
    passwords = seed.load(ledger, password=password)
    release = None
    if approve_release:
        admin = acc.actor_for(ledger, "u-admin")
        release = cfg.create_release(ledger, admin, "local-rules", "extract-v1")
        cfg.approve_release(ledger, admin, release["release_id"])
    return ledger, passwords, release
