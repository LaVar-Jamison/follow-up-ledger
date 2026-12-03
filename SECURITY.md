# Security policy

This is a prototype that runs on synthetic data only. It is not approved for real client information.

**Reporting.** Please report vulnerabilities privately to jamisonl2023@fau.edu rather than opening a public issue.
Include steps to reproduce. You will get a reply within a week.

**In place:** per-matter deny-by-default authorization on every route; salted PBKDF2-SHA256 password hashes;
server-side sessions in HttpOnly, SameSite=Strict cookies; CSRF tokens on every state-changing request;
Content-Security-Policy and other security headers; append-only audit log with gap check; minimal model payload
with an opaque matter reference; no secrets in the repository (`.env` and `var/` are git-ignored).

**Not in place (design only):** office identity provider, TLS termination, encryption at rest, rate limiting on sign-in.
Run only on localhost or behind HTTPS with `LEDGER_COOKIE_SECURE=1`.

Never commit API keys. `ANTHROPIC_API_KEY` is read from the environment only.
