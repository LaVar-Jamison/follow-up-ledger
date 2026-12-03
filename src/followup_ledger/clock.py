"""Injectable clock so due-soon and overdue logic can be tested (I-10, scenario S4)."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone


class Clock:
    """System clock, optionally pinned to a fixed calendar date."""

    def __init__(self, fixed_today: str | None = None):
        self._fixed = date.fromisoformat(fixed_today) if fixed_today else None
        self._offset = timedelta(0)

    def today(self) -> date:
        base = self._fixed or datetime.now().date()
        return base + self._offset

    def now(self) -> str:
        """ISO timestamp. With a pinned date the time of day still advances."""
        real = datetime.now(timezone.utc)
        if self._fixed is None and not self._offset:
            return real.isoformat(timespec="microseconds")
        d = self.today()
        return datetime.combine(d, real.timetz()).isoformat(timespec="microseconds")

    def set_today(self, iso: str) -> None:
        self._fixed = date.fromisoformat(iso)
        self._offset = timedelta(0)

    def advance(self, days: int) -> None:
        self._offset += timedelta(days=days)
