"""Read and write the three input tables as CSV."""

from __future__ import annotations

from pathlib import Path

import pandas as pd


def save_inputs(folder: Path, events: pd.DataFrame, calendar: pd.DataFrame, master: pd.DataFrame) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    events.to_csv(folder / "event_log.csv", index=False)
    calendar.to_csv(folder / "shift_calendar.csv", index=False)
    master.to_csv(folder / "machine_master.csv", index=False)


def load_inputs(folder: Path) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    events = pd.read_csv(folder / "event_log.csv", parse_dates=["start", "end"], keep_default_na=False)
    calendar = pd.read_csv(folder / "shift_calendar.csv", parse_dates=["shift_start", "shift_end"])
    master = pd.read_csv(folder / "machine_master.csv")
    return events, calendar, master
