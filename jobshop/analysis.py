"""Job-shop KPIs: where orders wait, how busy each resource is, setups, breakdowns, rejects."""

from __future__ import annotations

import numpy as np
import pandas as pd

WORKDAYS = {6, 0, 1, 2, 3}  # Sunday to Thursday: the days with most reports in this plant


def union_hours(starts: pd.Series, ends: pd.Series) -> float:
    """Length of the union of intervals, in hours (overlapping reports count once)."""
    total, cur_s, cur_e = 0.0, None, None
    for s, e in sorted(zip(starts, ends)):
        if cur_e is None or s > cur_e:
            if cur_e is not None:
                total += (cur_e - cur_s).total_seconds()
            cur_s, cur_e = s, e
        else:
            cur_e = max(cur_e, e)
    if cur_e is not None:
        total += (cur_e - cur_s).total_seconds()
    return total / 3600


def available_hours(first: pd.Timestamp, last: pd.Timestamp) -> float:
    days = pd.date_range(first.normalize(), last.normalize(), freq="D")
    return float(sum(d.dayofweek in WORKDAYS for d in days) * 24)


def orders(d: pd.DataFrame, v: pd.DataFrame) -> pd.DataFrame:
    t = d[~d["date_only"]]
    g = t.groupby("order")
    o = pd.DataFrame({
        "part": g["part"].first(),
        "order_qty": g["order_qty"].first(),
        "start": g["start"].min(),
        "end": g["end"].max(),
        "touch_h": g.apply(lambda x: union_hours(x["start"], x["end"]), include_groups=False),
        "operations": v.groupby("order").size(),
        "rejected": d.groupby("order")["rejected"].sum(),
        "breakdowns": d[d["report"] == "B"].groupby("order").size(),
        "rework": d.groupby("order")["rework"].any(),
    })
    o["breakdowns"] = o["breakdowns"].fillna(0).astype(int)
    o["lead_h"] = (o["end"] - o["start"]).dt.total_seconds() / 3600
    o["wait_h"] = (o["lead_h"] - o["touch_h"]).clip(lower=0)
    o["flow_efficiency"] = np.where(o["lead_h"] > 0, o["touch_h"] / o["lead_h"], np.nan)
    return o.reset_index().rename(columns={"index": "order"})


def resources(d: pd.DataFrame, v: pd.DataFrame) -> pd.DataFrame:
    t = d[~d["date_only"]]
    avail = available_hours(d["start"].min(), d["end"].max())
    period_h = (d["end"].max() - d["start"].min()).total_seconds() / 3600
    rows = []
    for (res, machine, dept), g in t.groupby(["resource", "machine", "department"]):
        all_rows = d[d["resource"] == res]
        setups = g[g["report"] == "S"]
        downs = g[g["report"] == "B"]
        w = v[(v["resource"] == res) & v["prev_end"].notna()]["wait_h"]
        busy = union_hours(g["start"], g["end"])
        rows.append({
            "resource": res, "machine": machine, "department": dept,
            "orders": all_rows["order"].nunique(), "reports": len(all_rows),
            "busy_h": busy, "utilisation": busy / avail,
            "production_h": union_hours(g.loc[g["report"] == "D", "start"], g.loc[g["report"] == "D", "end"]),
            "setup_h": union_hours(setups["start"], setups["end"]), "setups": len(setups),
            "breakdown_h": union_hours(downs["start"], downs["end"]), "breakdowns": len(downs),
            "completed": int(all_rows["completed"].sum()), "rejected": int(all_rows["rejected"].sum()),
            "arrivals_waited": int(w.size), "median_wait_h": float(w.median()) if w.size else np.nan,
            "total_wait_h": float(w.sum()), "avg_orders_waiting": float(w.sum() / period_h),
        })
    r = pd.DataFrame(rows)
    r["setup_share"] = r["setup_h"] / r["busy_h"].replace(0, np.nan)
    r["mttr_h"] = r["breakdown_h"] / r["breakdowns"].replace(0, np.nan)
    r["reject_rate"] = r["rejected"] / (r["completed"] + r["rejected"]).replace(0, np.nan)
    return r.sort_values("busy_h", ascending=False).reset_index(drop=True)


def weekly(o: pd.DataFrame) -> pd.DataFrame:
    w = o.set_index("end").resample("W-SAT").agg({"order": "count", "lead_h": "median"})
    return w.rename(columns={"order": "orders_finished", "lead_h": "median_lead_h"}).reset_index()


def headline(o: pd.DataFrame, r: pd.DataFrame, report: dict) -> str:
    fe = o["touch_h"].sum() / o["lead_h"].sum()
    q = r.sort_values("avg_orders_waiting", ascending=False).head(3)
    busy = r.head(3)
    bd = r.sort_values("breakdowns", ascending=False).iloc[0]
    rej = r.sort_values("rejected", ascending=False).iloc[0]
    lines = [
        f"{report['orders']} orders, {report['resources']} resources, {report['rows']:,} reports, "
        f"{report['first']:%d %b %Y} to {report['last']:%d %b %Y}",
        f"Date-only reports excluded from time metrics: {report['date_only_rows']} "
        f"(mostly {', '.join(list(report['date_only_by_resource'])[:2])})",
        "",
        f"Flow efficiency: orders are worked on {fe:.0%} of their lead time, waiting {1 - fe:.0%}",
        f"Median lead time {o['lead_h'].median() / 24:.1f} days, median touch time {o['touch_h'].median():.1f} h",
        "",
        "Longest queues (average orders waiting in front):",
        *[f"  {x.machine:<28} {x.avg_orders_waiting:5.1f}   median wait {x.median_wait_h:5.1f} h" for x in q.itertuples()],
        "Busiest resources (utilisation of a 24 h, Sunday-Thursday week):",
        *[f"  {x.machine:<28} {x.utilisation:5.0%}   setup share {x.setup_share:4.0%}" for x in busy.itertuples()],
        f"Most breakdowns: {bd.machine} ({bd.breakdowns}, MTTR {bd.mttr_h:.1f} h)",
        f"Most rejects: {rej.machine} ({rej.rejected} parts, {rej.reject_rate:.1%})",
    ]
    return "\n".join(lines)
