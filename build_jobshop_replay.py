"""Build docs/jobshop.html: a floor-map replay of the real job-shop log (4TU, Levy 2014)."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from build_replay import rle
from jobshop import analysis
from jobshop.load import load, visits

ROOT = Path(__file__).resolve().parent
FRAME_H = 0.5          # one frame per half hour
SHOWN = 18             # resources with their own tile; the rest share one "Other" tile
CODES = {"idle": 0, "D": 1, "S": 2, "B": 3}


def main() -> None:
    d, report = load(ROOT / "data_real" / "Production_Data.csv")
    v = visits(d)
    o = analysis.orders(d, v)
    r = analysis.resources(d, v)

    t0 = d["start"].min().normalize()
    t1 = d["end"].max().ceil("D")
    n = int((t1 - t0) / pd.Timedelta(hours=FRAME_H))
    edges = t0 + pd.to_timedelta(np.arange(n + 1) * FRAME_H, unit="h")
    fr = lambda ts: np.clip(((ts - t0) / pd.Timedelta(hours=FRAME_H)).to_numpy(), 0, n)

    order_of_tiles = r.sort_values(["department", "busy_h"], ascending=[True, False])
    top = set(r.sort_values("reports", ascending=False)["resource"].head(SHOWN))
    tiles = [x for x in order_of_tiles.itertuples() if x.resource in top]
    tile_of = {x.resource: i for i, x in enumerate(tiles)}
    other = len(tiles)
    res_tile = lambda res: tile_of.get(res, other)

    timed = d[~d["date_only"]]
    k = other + 1
    state = np.zeros((k, n), dtype=np.int8)          # 0 idle, 1 production, 2 setup, 3 breakdown
    busy = np.zeros((k, n), dtype=np.int16)          # orders being worked on
    queue = np.zeros((k, n), dtype=np.int16)         # orders waiting in front
    for row in timed.itertuples():
        i = res_tile(row.resource)
        a, b = int(fr(pd.Series([row.start]))[0]), int(np.ceil(fr(pd.Series([row.end]))[0]))
        b = max(b, a + 1)
        # breakdown (3) outranks setup (2) outranks production (1) when they share a frame
        state[i, a:b] = np.maximum(state[i, a:b], CODES[row.report])
    for row in v.itertuples():
        i = res_tile(row.resource)
        a, b = int(fr(pd.Series([row.start]))[0]), int(np.ceil(fr(pd.Series([row.end]))[0]))
        busy[i, a:max(b, a + 1)] += 1
        if pd.notna(row.prev_end):
            qa = int(fr(pd.Series([row.prev_end]))[0])
            queue[i, qa:a] += 1
    wip = np.zeros(n, dtype=np.int16)
    done = np.zeros(n, dtype=np.int16)
    for row in o.dropna(subset=["start", "end"]).itertuples():
        a, b = int(fr(pd.Series([row.start]))[0]), int(fr(pd.Series([row.end]))[0])
        wip[a:b] += 1
        done[b:] += 1

    def tile_meta(x):
        return {"name": x.machine, "dept": x.department, "util": round(x.utilisation, 3),
                "setup": round(0 if pd.isna(x.setup_share) else x.setup_share, 3),
                "breakdowns": int(x.breakdowns), "rejected": int(x.rejected),
                "medianWait": None if pd.isna(x.median_wait_h) else round(x.median_wait_h, 1),
                "avgQueue": round(x.avg_orders_waiting, 1)}

    others = r[~r["resource"].isin(top)]
    meta = [tile_meta(x) for x in tiles] + [{
        "name": f"{len(others)} other machines", "dept": "Other", "util": None, "setup": None,
        "breakdowns": int(others["breakdowns"].sum()), "rejected": int(others["rejected"].sum()),
        "medianWait": None, "avgQueue": round(others["avg_orders_waiting"].sum(), 1)}]

    fe = o["touch_h"].sum() / o["lead_h"].sum()
    data = {
        "start": str(t0.date()), "frameH": FRAME_H, "frames": n,
        "tiles": meta,
        "state": [rle(s.tolist()) for s in state],
        "busy": [rle(s.tolist()) for s in busy],
        "queue": [rle(s.tolist()) for s in queue],
        "wip": wip.tolist(), "done": done.tolist(),
        "summary": {
            "orders": report["orders"], "resources": report["resources"], "reports": report["rows"],
            "flowEff": round(fe, 3), "medianLeadDays": round(o["lead_h"].median() / 24, 1),
            "medianTouchH": round(o["touch_h"].median(), 1), "dateOnly": report["date_only_rows"],
            "rejected": int(d["rejected"].sum()), "breakdowns": int((d["report"] == "B").sum()),
            "parts": report["parts"],
        },
    }
    html = (ROOT / "replay" / "jobshop_template.html").read_text()
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    out = ROOT / "docs" / "jobshop.html"
    out.write_text(html.replace("/*__DATA__*/null", blob))
    print(f"{n} frames, {len(meta)} tiles, flow efficiency {fe:.1%}. Wrote {out} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
