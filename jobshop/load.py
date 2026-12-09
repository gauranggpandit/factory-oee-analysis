"""Load and clean the 4TU production log, and convert it to the oee.schema event log.

Cleaning decisions (each one is counted in the returned report):

1. Report type S = setup, D = production ("done"), B = breakdown.
2. Rows with Span 000:00 that start at exactly midnight are date-only reports:
   the ERP stored the day but no clock time and filled in a default duration
   (1 h or 1 h 15). Their quantities are real, their times are not, so they are
   kept for counts and excluded from every time-based metric.
3. Consecutive reports of the same order on the same resource form one visit
   (an operation can be reported in several parts across shifts).
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

from oee.schema import CHANGEOVER, DOWN, EVENT_COLUMNS, RUN

STATE = {"D": RUN, "S": CHANGEOVER, "B": DOWN}
COLS = {
    "Case ID": "order", "Activity": "activity", "Resource": "resource",
    "Start Timestamp": "start", "Complete Timestamp": "end", "Span": "span",
    "Work Order  Qty": "order_qty", "Part Desc.": "part", "Worker ID": "worker",
    "Report Type": "report", "Qty Completed": "completed", "Qty Rejected": "rejected",
    "Qty for MRB": "mrb", "Rework": "rework",
}


def department(resource: str) -> str:
    r = resource.lower()
    for key, name in (("quality", "Quality check"), ("packing", "Packing"), ("lapping", "Lapping"),
                      ("laser", "Laser marking"), ("grinding", "Grinding"), ("turning", "Turning & milling"),
                      ("milling", "Turning & milling"), ("wire", "Wire cutting & EDM"),
                      ("sinking", "Wire cutting & EDM")):
        if key in r:
            return name
    return "Other"


def short_name(resource: str) -> str:
    """'Machine 4 - Turning & Milling' -> 'M4 Turning & Milling'."""
    m = re.search(r"Machine\s*(\d+)", resource)
    rest = re.sub(r"Machine\s*\d+\s*-?\s*|-\s*Machine\s*\d+", "", resource).strip(" -")
    return f"M{m.group(1)} {rest}" if m else resource


def load(path: Path) -> tuple[pd.DataFrame, dict]:
    raw = pd.read_csv(path)
    d = raw.rename(columns=COLS)
    for c in ("start", "end"):
        d[c] = pd.to_datetime(d[c], format="%Y/%m/%d %H:%M:%S.%f")
    d["state"] = d["report"].map(STATE)
    d["rework"] = d["rework"].eq("Y")
    d["date_only"] = d["span"].eq("000:00") & (d["start"] == d["start"].dt.normalize())
    d["hours"] = (d["end"] - d["start"]).dt.total_seconds() / 3600
    d["department"] = d["resource"].map(department)
    d["machine"] = d["resource"].map(short_name)
    d = d.sort_values(["order", "start", "end"]).reset_index(drop=True)
    report = {
        "rows": len(d),
        "orders": d["order"].nunique(),
        "resources": d["resource"].nunique(),
        "workers": d["worker"].nunique(),
        "parts": d["part"].nunique(),
        "first": d["start"].min(),
        "last": d["end"].max(),
        "date_only_rows": int(d["date_only"].sum()),
        "date_only_by_resource": d[d["date_only"]]["machine"].value_counts().head(5).to_dict(),
        "report_types": d["report"].value_counts().to_dict(),
    }
    return d, report


def visits(d: pd.DataFrame) -> pd.DataFrame:
    """One row per order x resource visit, from reliable (timed) rows only."""
    t = d[~d["date_only"]].sort_values(["order", "start"])
    new = (t["resource"] != t.groupby("order")["resource"].shift())
    t = t.assign(visit=new.cumsum())
    v = t.groupby("visit").agg(order=("order", "first"), resource=("resource", "first"),
                               machine=("machine", "first"), department=("department", "first"),
                               part=("part", "first"), start=("start", "min"), end=("end", "max"),
                               completed=("completed", "sum"), rejected=("rejected", "sum"),
                               breakdown=("report", lambda s: (s == "B").any()))
    v = v.sort_values(["order", "start"]).reset_index(drop=True)
    v["prev_end"] = v.groupby("order")["end"].shift()
    v["wait_h"] = ((v["start"] - v["prev_end"]).dt.total_seconds() / 3600).clip(lower=0)
    return v


def to_event_log(d: pd.DataFrame) -> pd.DataFrame:
    """Timed reports in the oee.schema event-log format (product = part description).

    Note: unlike a line, several orders can be reported on one resource at once
    (Quality Check, Packing), so intervals may overlap.
    """
    t = d[~d["date_only"]]
    out = pd.DataFrame({"machine": t["machine"], "start": t["start"], "end": t["end"], "state": t["state"],
                        "reason": "", "product": t["part"], "good": t["completed"], "reject": t["rejected"]})
    return out[EVENT_COLUMNS].sort_values(["machine", "start"]).reset_index(drop=True)
