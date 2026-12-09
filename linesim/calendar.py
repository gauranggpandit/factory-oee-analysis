"""Shift plan: three 8-hour shifts, Monday 06:00 to Saturday 06:00."""

from __future__ import annotations

import bisect

import pandas as pd

SHIFTS = (("Early", 6), ("Late", 14), ("Night", 22))
SHIFT_HOURS = 8
WORKING_DAYS = 5  # Mon-Fri start days; Friday's night shift ends Saturday 06:00


def make_shift_calendar(start: str, weeks: int) -> pd.DataFrame:
    """One row per planned shift. `start` must be a Monday 06:00."""
    t0 = pd.Timestamp(start)
    if t0.weekday() != 0 or t0.hour != 6:
        raise ValueError("start must be a Monday at 06:00")
    rows = []
    for week in range(weeks):
        for day in range(WORKING_DAYS):
            base = t0.normalize() + pd.Timedelta(days=7 * week + day)
            for name, hour in SHIFTS:
                s = base + pd.Timedelta(hours=hour)
                rows.append((s, s + pd.Timedelta(hours=SHIFT_HOURS), name))
    return pd.DataFrame(rows, columns=["shift_start", "shift_end", "shift"])


class PlanLookup:
    """Fast lookups in simulation seconds (seconds since the calendar's first shift)."""

    def __init__(self, calendar: pd.DataFrame):
        t0 = calendar["shift_start"].iloc[0]
        self.starts = [(s - t0).total_seconds() for s in calendar["shift_start"]]
        self.ends = [(e - t0).total_seconds() for e in calendar["shift_end"]]
        self.names = list(calendar["shift"])
        self.horizon = self.ends[-1]

    def _index(self, t: float) -> int:
        """Index of the last shift starting at or before t, or -1."""
        return bisect.bisect_right(self.starts, t) - 1

    def is_planned(self, t: float) -> bool:
        i = self._index(t)
        return i >= 0 and t < self.ends[i]

    def next_start(self, t: float) -> float | None:
        i = bisect.bisect_right(self.starts, t)
        return self.starts[i] if i < len(self.starts) else None

    def shift_name(self, t: float) -> str | None:
        i = self._index(t)
        return self.names[i] if i >= 0 and t < self.ends[i] else None
