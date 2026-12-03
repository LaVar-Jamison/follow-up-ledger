"""ACC: Access Control (I-14, FR-15, NFR-05, NFR-06, CT-01, CT-04).

Prototype realization of NFR-06 (CH-5): local accounts with salted PBKDF2 password
hashes and server-side sessions, behind the same authenticate/authorize interface an
office identity provider would sit behind. Deny is the default: a user sees a matter
only with a matter_access row.
"""
from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone

from . import aud
from .core import Actor, Ledger
from .errors import Forbidden

PBKDF2_ROUNDS = 240_000


def hash_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, PBKDF2_ROUNDS)
    return f"pbkdf2_sha256${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, rounds, salt_hex, digest_hex = stored.split("$")
    except ValueError:
        return False
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), int(rounds))
    return hmac.compare_digest(digest.hex(), digest_hex)


def actor_for(ledger: Ledger, user_id: str) -> Actor:
    with ledger.read() as conn:
        row = conn.execute("SELECT user_id, role, name, active FROM user WHERE user_id=?", (user_id,)).fetchone()
    if not row or not row["active"]:
        raise Forbidden("Unknown or inactive user.")
    return Actor(actor_id=row["user_id"], role=row["role"], name=row["name"])


def login(ledger: Ledger, user_id: str, password: str) -> tuple[str, str]:
    """Returns (session token, csrf token). Logs both outcomes."""
    with ledger.read() as conn:
        row = conn.execute("SELECT * FROM user WHERE user_id=?", (user_id,)).fetchone()
    ok = bool(row and row["active"] and verify_password(password, row["password_hash"]))
    who = Actor(actor_id=(user_id or "anonymous")[:64], role="unknown")
    if not ok:
        with ledger.tx():  # recorded in its own transaction so the refusal does not roll it back
            aud.append(ledger, who, "login_failure", object_ref=f"user:{user_id[:64]}")
        raise Forbidden("Sign-in failed.")
    with ledger.tx() as conn:
        aud.append(ledger, who, "login_success", object_ref=f"user:{user_id}")
        token, csrf = secrets.token_urlsafe(32), secrets.token_urlsafe(24)
        now = datetime.now(timezone.utc)
        conn.execute("INSERT INTO session VALUES (?,?,?,?,?)",
                     (token, user_id, csrf, now.isoformat(),
                      (now + timedelta(hours=ledger.settings.session_hours)).isoformat()))
    return token, csrf


def logout(ledger: Ledger, token: str) -> None:
    with ledger.tx() as conn:
        conn.execute("DELETE FROM session WHERE token=?", (token,))


def authenticate(ledger: Ledger, token: str | None) -> tuple[Actor, str]:
    """I-14 authenticate(session). Returns the actor and the session's CSRF token."""
    if not token:
        raise Forbidden("Sign in required.")
    with ledger.read() as conn:
        row = conn.execute(
            "SELECT s.user_id, s.csrf, s.expires_at, u.active FROM session s JOIN user u USING(user_id)"
            " WHERE s.token=?", (token,)).fetchone()
    if not row or not row["active"] or row["expires_at"] < datetime.now(timezone.utc).isoformat():
        raise Forbidden("Session expired. Sign in again.")
    return actor_for(ledger, row["user_id"]), row["csrf"]


def is_authorized(ledger: Ledger, actor: Actor, matter_id: str) -> bool:
    if actor.is_system:
        return False
    with ledger.read() as conn:
        return conn.execute("SELECT 1 FROM matter_access a JOIN user u USING(user_id)"
                            " WHERE a.user_id=? AND a.matter_id=? AND u.active=1",
                            (actor.actor_id, matter_id)).fetchone() is not None


def require(ledger: Ledger, actor: Actor, matter_id: str, action: str = "view") -> None:
    """I-14 authorize(user, matter, action). Deny is the default; a denial returns no item data."""
    if not is_authorized(ledger, actor, matter_id):
        with ledger.tx():
            aud.append(ledger, actor, "access_denied", matter_id=matter_id, object_ref=f"matter:{matter_id}",
                       after={"action": action})
        raise Forbidden("You are not authorized for this matter.")


def authorized_matters(ledger: Ledger, actor: Actor) -> list[str]:
    with ledger.read() as conn:
        return [r[0] for r in conn.execute(
            "SELECT matter_id FROM matter_access WHERE user_id=? ORDER BY matter_id", (actor.actor_id,))]


def log_view(ledger: Ledger, actor: Actor, matter_id: str, what: str) -> None:
    """FR-15: every view of a matter is recorded with person and time."""
    with ledger.tx():
        aud.append(ledger, actor, "matter_view", matter_id=matter_id, object_ref=what)
