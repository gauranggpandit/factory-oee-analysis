"""OEE calculations on a machine-state event log (see oee.schema).

Definitions (time-based loss tree, per machine):

    planned        = shift time in the calendar (minus NO_DATA gaps)
    external       = STARVED + BLOCKED (caused by neighbours, not the machine)
    available      = planned - external
    run            = RUN + MINOR_STOP
    ideal          = sum(ideal_cycle_s * (good + reject))
    fully_productive = sum(ideal_cycle_s * good)

    Availability   = run / available        (lost to DOWN, CHANGEOVER)
    Performance    = ideal / run            (lost to MINOR_STOP, slow running)
    Quality        = good / (good + reject)
    OEE            = A * P * Q = fully_productive / available

`oee_in_line` = fully_productive / planned also charges starved and blocked
time, so it shows how much of the shift the machine really produced.

Line OEE = good units out of the last machine * the line's ideal cycle
(the slowest nameplate machine for that product) / planned time.

Always aggregate by summing times and counts first and dividing last.
Averaging per-shift percentages gives wrong totals.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .schema import ACTIVE_STATES, BLOCKED, CHANGEOVER, DOWN, MINOR_STOP, RUN, STARVED, STATES

TIME_COLS = [f"{s.lower()}_s" for s in STATES]


# ---------------------------------------------------------------- preparation
def split_by_shift(events: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """Clip intervals to planned shifts and split those that cross a shift boundary.

    Counts are pro-rated by overlap. Time outside the calendar is dropped.
    Adds shift_start, shift, overlap_s.
    """
    cal = calendar.sort_values("shift_start").reset_index(drop=True)
    s_start = cal["shift_start"].to_numpy()
    s_end = cal["shift_end"].to_numpy()
    ev = events.reset_index(drop=True)
    first = np.searchsorted(s_end, ev["start"].to_numpy(), side="right")
    last = np.searchsorted(s_start, ev["end"].to_numpy(), side="left") - 1
    n = np.clip(last - first + 1, 0, None)
    rep = ev.loc[ev.index.repeat(n)].copy()
    rep["shift_idx"] = np.repeat(first, n) + rep.groupby(level=0).cumcount().to_numpy()
    rep = rep.reset_index(drop=True)
    si = rep["shift_idx"].to_numpy()
    lo = np.maximum(rep["start"].to_numpy(), s_start[si])
    hi = np.minimum(rep["end"].to_numpy(), s_end[si])
    overlap = (hi - lo) / np.timedelta64(1, "s")
    full = (rep["end"] - rep["start"]).dt.total_seconds().to_numpy()
    frac = np.divide(overlap, full, out=np.ones_like(overlap), where=full > 0)
    rep["overlap_s"] = overlap
    rep["good"] = rep["good"] * frac
    rep["reject"] = rep["reject"] * frac
    rep["shift_start"] = s_start[si]
    rep["shift"] = cal["shift"].to_numpy()[si]
    keep = (overlap > 0) | (rep["good"] + rep["reject"] > 0)
    return rep.loc[keep].drop(columns="shift_idx").reset_index(drop=True)


def _with_ideal(df: pd.DataFrame, master: pd.DataFrame) -> pd.DataFrame:
    out = df.merge(master[["machine", "product", "ideal_cycle_s"]], on=["machine", "product"], how="left")
    out["ideal_cycle_s"] = out["ideal_cycle_s"].fillna(0.0)
    out["ideal_s"] = out["ideal_cycle_s"] * (out["good"] + out["reject"])
    out["fully_productive_s"] = out["ideal_cycle_s"] * out["good"]
    return out


# ---------------------------------------------------------------- KPI maths
def add_kpis(df: pd.DataFrame) -> pd.DataFrame:
    """Add loss-tree times and A/P/Q/OEE to a frame of summed *_s columns and counts."""
    d = df.copy()
    for c in TIME_COLS:
        if c not in d:
            d[c] = 0.0
    d["no_data_s"] = (d["planned_s"] - d[[c for c in TIME_COLS if c != "planned_stop_s"]].sum(axis=1)).clip(lower=0)
    d["external_s"] = d["starved_s"] + d["blocked_s"]
    d["available_s"] = d["planned_s"] - d["external_s"] - d["no_data_s"]
    d["run_time_s"] = d["run_s"] + d["minor_stop_s"]
    d["speed_loss_s"] = d["run_s"] - d["ideal_s"]
    d["quality_loss_s"] = d["ideal_s"] - d["fully_productive_s"]
    safe = lambda a, b: np.divide(a, b, out=np.full(len(d), np.nan), where=b > 0)
    d["availability"] = safe(d["run_time_s"].to_numpy(), d["available_s"].to_numpy())
    d["performance"] = safe(d["ideal_s"].to_numpy(), d["run_time_s"].to_numpy())
    d["quality"] = safe(d["good"].to_numpy(), (d["good"] + d["reject"]).to_numpy())
    d["oee"] = safe(d["fully_productive_s"].to_numpy(), d["available_s"].to_numpy())
    d["oee_in_line"] = safe(d["fully_productive_s"].to_numpy(), (d["planned_s"] - d["no_data_s"]).to_numpy())
    return d


def machine_shift_facts(events: pd.DataFrame, calendar: pd.DataFrame, master: pd.DataFrame) -> pd.DataFrame:
    """One row per machine x shift x product with summed times, counts and KPIs.

    This is the main fact table for the dashboard. Planned time is split across
    products in proportion to their logged time in the shift.
    """
    sp = _with_ideal(split_by_shift(events, calendar), master)
    sp["state_col"] = sp["state"].str.lower() + "_s"
    keys = ["machine", "shift_start", "shift", "product"]
    times = sp.pivot_table(index=keys, columns="state_col", values="overlap_s", aggfunc="sum", fill_value=0.0)
    sums = sp.groupby(keys)[["good", "reject", "ideal_s", "fully_productive_s"]].sum()
    f = times.join(sums).reset_index()
    for c in TIME_COLS:
        if c not in f:
            f[c] = 0.0
    shift_len = (calendar["shift_end"] - calendar["shift_start"]).dt.total_seconds()
    shift_len.index = calendar["shift_start"]
    logged = f[TIME_COLS].sum(axis=1) - f["planned_stop_s"]
    share = logged / logged.groupby([f["machine"], f["shift_start"]]).transform("sum").replace(0, np.nan)
    f["planned_s"] = f["shift_start"].map(shift_len) * share.fillna(0)
    return add_kpis(f)


def summarise(facts: pd.DataFrame, by: list[str]) -> pd.DataFrame:
    """Re-aggregate the fact table by any dimensions, summing first, dividing last."""
    num = [c for c in facts.columns if c.endswith("_s") and c not in ("ideal_cycle_s",)] + ["good", "reject"]
    raw = [c for c in num if c not in ("no_data_s", "external_s", "available_s", "run_time_s",
                                         "speed_loss_s", "quality_loss_s")]
    return add_kpis(facts.groupby(by, as_index=False)[raw].sum())


def line_oee(events: pd.DataFrame, calendar: pd.DataFrame, master: pd.DataFrame) -> pd.DataFrame:
    """Line OEE per shift, measured at the last machine against the constraint's nameplate."""
    last = master.loc[master["position"].idxmax(), "machine"]
    line_cycle = master.groupby("product")["ideal_cycle_s"].max().rename("line_cycle_s")
    sp = split_by_shift(events[events["machine"] == last], calendar).join(line_cycle, on="product")
    sp["fp_s"] = sp["good"] * sp["line_cycle_s"].fillna(0)
    out = sp.groupby(["shift_start", "shift"], as_index=False).agg(good=("good", "sum"), fully_productive_s=("fp_s", "sum"))
    cal = calendar.assign(planned_s=(calendar["shift_end"] - calendar["shift_start"]).dt.total_seconds())
    out = cal[["shift_start", "shift", "planned_s"]].merge(out, on=["shift_start", "shift"], how="left").fillna(0)
    out["line_oee"] = out["fully_productive_s"] / out["planned_s"]
    return out


# ---------------------------------------------------------------- stops and reliability
def _merge_runs(df: pd.DataFrame, mask: pd.Series) -> pd.DataFrame:
    """Merge consecutive rows (per machine, time-ordered) where mask is True into episodes."""
    d = df.sort_values(["machine", "start"]).assign(_m=mask.reindex(df.index).to_numpy())
    new = (d["_m"] != d.groupby("machine")["_m"].shift()) | (d["start"] != d.groupby("machine")["end"].shift())
    d["_ep"] = new.cumsum()
    ep = d[d["_m"]].groupby("_ep").agg(machine=("machine", "first"), start=("start", "first"), end=("end", "last"),
                                         state=("state", "first"), reason=("reason", "first"),
                                         product=("product", "first"))
    ep["duration_s"] = (ep["end"] - ep["start"]).dt.total_seconds()
    return ep.reset_index(drop=True)


def stop_events(events: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """Every own-cause stop (DOWN, MINOR_STOP, CHANGEOVER), clipped to planned time, tagged with its shift."""
    stops = events[events["state"].isin([DOWN, MINOR_STOP, CHANGEOVER])].copy()
    stops["stop_id"] = np.arange(len(stops))
    sp = split_by_shift(stops, calendar)
    out = sp.groupby("stop_id").agg(machine=("machine", "first"), start=("start", "first"), end=("end", "first"),
                                     state=("state", "first"), reason=("reason", "first"),
                                     product=("product", "first"), shift=("shift", "first"),
                                     shift_start=("shift_start", "first"), duration_s=("overlap_s", "sum"))
    return out.reset_index(drop=True)


def reliability(events: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """MTBF (run hours per breakdown) and MTTR (minutes) per machine, plus MTTR per shift."""
    sp = split_by_shift(events, calendar)
    run_h = sp[sp["state"].isin([RUN, MINOR_STOP])].groupby("machine")["overlap_s"].sum() / 3600
    stops = stop_events(events, calendar)
    downs = stops[stops["state"] == DOWN]
    out = pd.DataFrame({"run_h": run_h, "breakdowns": downs.groupby("machine").size()}).fillna(0)
    out["mtbf_h"] = out["run_h"] / out["breakdowns"].replace(0, np.nan)
    out["mttr_min"] = downs.groupby("machine")["duration_s"].mean() / 60
    by_shift = (downs.groupby(["machine", "shift"])["duration_s"].mean() / 60).unstack()
    out = out.join(by_shift.add_prefix("mttr_min_"))
    return out.reset_index().rename(columns={"index": "machine"})


def pareto(stops: pd.DataFrame, bottleneck: str | None = None) -> pd.DataFrame:
    """Stop reasons ranked by lost minutes, with cumulative share."""
    p = stops.groupby(["machine", "state", "reason"], as_index=False).agg(
        stops=("duration_s", "size"), minutes=("duration_s", lambda s: s.sum() / 60))
    p = p.sort_values("minutes", ascending=False).reset_index(drop=True)
    p["share"] = p["minutes"] / p["minutes"].sum()
    p["cum_share"] = p["share"].cumsum()
    if bottleneck is not None:
        p["on_bottleneck"] = p["machine"] == bottleneck
    return p


# ---------------------------------------------------------------- bottleneck
def bottleneck(events: pd.DataFrame, calendar: pd.DataFrame) -> pd.DataFrame:
    """Rank machines by the active period method (Roser et al., 2001).

    A machine is active when it is not waiting on a neighbour (RUN, MINOR_STOP,
    DOWN, CHANGEOVER). The machine with the longest average uninterrupted
    active period constrains the line most often.
    """
    sp = split_by_shift(events, calendar).rename(columns={"overlap_s": "dur"})
    # Rebuild clipped start/end so active periods do not bridge weekends.
    sp["start"] = sp[["start", "shift_start"]].max(axis=1)
    sp["end"] = sp["start"] + pd.to_timedelta(sp["dur"], unit="s")
    active = sp["state"].isin(ACTIVE_STATES)
    periods = _merge_runs(sp, active)
    sp["dur_h"] = sp["dur"] / 3600
    total = sp.groupby("machine")["dur_h"].sum()
    out = pd.DataFrame({
        "mean_active_period_min": periods.groupby("machine")["duration_s"].mean() / 60,
        "active_share": sp[active].groupby("machine")["dur_h"].sum() / total,
        "starved_share": sp[sp["state"] == STARVED].groupby("machine")["dur_h"].sum() / total,
        "blocked_share": sp[sp["state"] == BLOCKED].groupby("machine")["dur_h"].sum() / total,
    }).fillna(0).sort_values("mean_active_period_min", ascending=False)
    out["rank"] = np.arange(1, len(out) + 1)
    return out.reset_index().rename(columns={"index": "machine"})
