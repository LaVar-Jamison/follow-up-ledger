"""Shared runtime context: one SQLite connection, a lock, the clock, and settings.

All components run in one process (Section 8.1) but are separate modules that talk
through the functions named after the interfaces in Section 7.4.
"""
from __future__ import annotations

import json
import secrets
import threading
from contextlib import contextmanager
from dataclasses import dataclass

from . import db
from .clock import Clock
from .settings import Settings


@dataclass(frozen=True)
class Actor:
    """Who performs an action. kind is 'person' or 'system' (G10)."""
    actor_id: str
    role: str
    kind: str = "person"
    name: str = ""

    @property
    def is_system(self) -> bool:
        return self.kind == "system"


SYSTEM = Actor(actor_id="system", role="system", kind="system", name="Follow-Up Ledger (system)")


def new_id(prefix: str) -> str:
    return f"{prefix}-{secrets.token_hex(5)}"


def dumps(obj) -> str | None:
    return None if obj is None else json.dumps(obj, sort_keys=True, default=str)


class Ledger:
    def __init__(self, settings: Settings, clock: Clock | None = None):
        self.settings = settings
        self.clock = clock or Clock(settings.today)
        self.conn = db.connect(settings.db_path)
        self.lock = threading.RLock()
        self._sp = 0
        from .providers import ProviderRegistry  # local import: providers depend on settings only
        self.providers = ProviderRegistry(settings)

    @contextmanager
    def tx(self):
        """Write transaction. Nested calls become savepoints; any exception rolls back."""
        with self.lock:
            if self.conn.in_transaction:
                self._sp += 1
                name = f"sp{self._sp}"
                self.conn.execute(f"SAVEPOINT {name}")
                try:
                    yield self.conn
                    self.conn.execute(f"RELEASE {name}")
                except BaseException:
                    self.conn.execute(f"ROLLBACK TO {name}")
                    self.conn.execute(f"RELEASE {name}")
                    raise
            else:
                self.conn.execute("BEGIN IMMEDIATE")
                try:
                    yield self.conn
                    self.conn.execute("COMMIT")
                except BaseException:
                    self.conn.execute("ROLLBACK")
                    raise

    @contextmanager
    def read(self):
        with self.lock:
            yield self.conn

    def close(self) -> None:
        self.conn.close()
