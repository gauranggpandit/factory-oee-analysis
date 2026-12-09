"""Hand-checkable cases for the OEE maths, plus consistency checks on a short simulation."""

import numpy as np
import pandas as pd
import pytest

from linesim.config import DEFAULT
from linesim.simulation import simulate
from oee import engine

T0 = pd.Timestamp("2026-01-05 06:00")
CAL = pd.DataFrame({"shift_start": [T0, T0 + pd.Timedelta(hours=8)],
                    "shift_end": [T0 + pd.Timedelta(hours=8), T0 + pd.Timedelta(hours=16)],
                    "shift": ["Early", "Late"]})
MASTER = pd.DataFrame({"machine": ["M"], "position": [1], "product": ["P"], "ideal_cycle_s": [1.0]})


def ev(rows):
    """rows: (start_h, end_h, state, good, reject)"""
    return pd.DataFrame([{"machine": "M", "start": T0 + pd.Timedelta(hours=a), "end": T0 + pd.Timedelta(hours=b),
                          "state": s, "reason": "", "product": "P", "good": g, "reject": r}
                         for a, b, s, g, r in rows])


def test_textbook_shift():
    # 8 h shift: 1 h breakdown, 1 h starved, 6 h run making 18,000 units (ideal 21,600), 180 rejects.
    e = ev([(0, 1, "DOWN", 0, 0), (1, 2, "STARVED", 0, 0), (2, 8, "RUN", 17_820, 180)])
    f = engine.summarise(engine.machine_shift_facts(e, CAL.iloc[:1], MASTER), ["machine"]).iloc[0]
    assert f.availability == pytest.approx(6 / 7)            # starved time is excluded
    assert f.performance == pytest.approx(18_000 / 21_600)
    assert f.quality == pytest.approx(0.99)
    assert f.oee == pytest.approx(f.availability * f.performance * f.quality)
    assert f.oee_in_line == pytest.approx(17_820 / 28_800)   # starved time charged


def test_split_prorates_counts_and_drops_unplanned_time():
    # RUN from 12:00 to 22:00 crosses the 14:00 boundary and runs past the plan end (22:00 = end of Late).
    e = ev([(6, 18, "RUN", 1200, 0)])
    sp = engine.split_by_shift(e, CAL)
    assert list(sp["shift"]) == ["Early", "Late"]
    assert sp["overlap_s"].tolist() == [2 * 3600, 8 * 3600]
    assert sp["good"].tolist() == pytest.approx([200, 800])  # 2 h and 8 h of 12 h


def test_ratio_of_sums_not_mean_of_ratios():
    # Shift 1 perfect. Shift 2: 6 h starved, 1 h run, 1 h down -> OEE 50% of 2 available hours.
    e = ev([(0, 8, "RUN", 28_800, 0), (8, 14, "STARVED", 0, 0), (14, 15, "RUN", 3_600, 0), (15, 16, "DOWN", 0, 0)])
    facts = engine.machine_shift_facts(e, CAL, MASTER)
    total = engine.summarise(facts, ["machine"]).iloc[0]
    assert total.oee == pytest.approx(9 / 10)
    assert facts["oee"].mean() == pytest.approx(0.75)  # the wrong way gives a different answer


@pytest.fixture(scope="module")
def short_run():
    return simulate(DEFAULT.scaled(weeks=1))


def test_loss_tree_closes(short_run):
    facts = engine.summarise(engine.machine_shift_facts(*short_run), ["machine"])
    parts = facts[["down_s", "changeover_s", "external_s", "minor_stop_s", "speed_loss_s",
                   "quality_loss_s", "fully_productive_s", "no_data_s"]].sum(axis=1)
    np.testing.assert_allclose(parts, facts["planned_s"], rtol=1e-6)
    np.testing.assert_allclose(facts["planned_s"], 5 * 24 * 3600, rtol=1e-6)


def test_counts_survive_shift_split(short_run):
    events, calendar, master = short_run
    facts = engine.machine_shift_facts(events, calendar, master)
    planned_counts = engine.split_by_shift(events, calendar).groupby("machine")["good"].sum()
    np.testing.assert_allclose(facts.groupby("machine")["good"].sum().sort_index(), planned_counts.sort_index())


def test_finds_the_built_in_bottleneck(short_run):
    assert engine.bottleneck(*short_run[:2]).iloc[0]["machine"] == "Labeller"
