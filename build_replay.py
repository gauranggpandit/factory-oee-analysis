"""Export one simulated week as replay data and build docs/line.html (GitHub Pages).

Runs the baseline line and a "Labeller fixed" line with the same random streams,
samples both every minute, and inlines the data into replay/template.html.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from linesim.config import DEFAULT, with_machine
from linesim.simulation import Line

WEEK = 2          # week 1 starts with empty conveyors, so show week 2
FRAME_S = 60      # one frame per simulated minute
SAMPLE_S = 5      # state samples per frame, the frame shows the most common one
BUFFER_SAMPLE_S = 10
ROOT = Path(__file__).resolve().parent

SCENARIOS = {
    "base": ("Today", lambda c: c),
    "fixed": ("Labeller fixed: jams halved, full rated speed",
              lambda c: with_machine(c, "Labeller", jam_prob_per_batch=0.01, actual_speed=1.0)),
}


def rle(values: list[int]) -> list[int]:
    """Run-length encode as [value, count, value, count, ...]."""
    out: list[int] = []
    for v in values:
        if out and out[-2] == v:
            out[-1] += 1
        else:
            out += [int(v), 1]
    return out


def frames_for(cfg) -> dict:
    line = Line(cfg.scaled(weeks=WEEK))
    events, calendar, master = line.run(sample_buffers_s=BUFFER_SAMPLE_S)
    t0 = calendar["shift_start"].iloc[0]
    week = calendar[(calendar["shift_start"] >= t0 + pd.Timedelta(days=7 * (WEEK - 1)))
                    & (calendar["shift_start"] < t0 + pd.Timedelta(days=7 * WEEK))]
    w0 = (week["shift_start"].iloc[0] - t0).total_seconds()
    w1 = (week["shift_end"].iloc[-1] - t0).total_seconds()
    n = int((w1 - w0) // FRAME_S)
    sec = lambda s: (s - t0).dt.total_seconds().to_numpy()

    products = [p.name for p in cfg.products]
    label_id: dict[str, int] = {}
    machines = {}
    samples = w0 + np.arange(n * FRAME_S // SAMPLE_S) * SAMPLE_S + SAMPLE_S / 2
    for name in [m.name for m in cfg.machines]:
        ev = events[events["machine"] == name].sort_values("start")
        keys = (ev["state"] + "|" + ev["reason"]).to_numpy()
        ids = np.array([label_id.setdefault(k, len(label_id)) for k in keys])
        idx = np.searchsorted(sec(ev["start"]), samples, side="right") - 1
        per_frame = ids[idx].reshape(n, FRAME_S // SAMPLE_S)
        mode = [int(np.bincount(row).argmax()) for row in per_frame]
        # product shown on each machine at the end of each frame
        prod = ev["product"].to_numpy()[idx.reshape(n, -1)[:, -1]]
        machines[name] = {"label": rle(mode), "product": rle([products.index(x) if x in products else -1 for x in prod])}
    labels = [k for k, _ in sorted(label_id.items(), key=lambda kv: kv[1])]

    buf = np.array(line.buffer_samples, dtype=float)
    frame_edges = w0 + np.arange(n + 1) * FRAME_S
    which = np.digitize(buf[:, 0], frame_edges) - 1
    ok = (which >= 0) & (which < n)
    levels = []
    for j in range(1, buf.shape[1]):
        s = np.bincount(which[ok], weights=buf[ok, j], minlength=n)
        c = np.bincount(which[ok], minlength=n)
        levels.append(np.round(s / np.maximum(c, 1)).astype(int).tolist())

    # cumulative good bottles out of the line and fully productive time (for OEE so far)
    last = cfg.machines[-1].name
    line_cycle = master.groupby("product")["ideal_cycle_s"].max()
    out = events[(events["machine"] == last) & (events["good"] > 0)].sort_values("start")
    st, en = sec(out["start"]), sec(out["end"])
    good = out["good"].to_numpy(float)
    fp = good * out["product"].map(line_cycle).to_numpy(float)
    xs = np.column_stack([st, en]).ravel()
    cg = np.column_stack([np.r_[0, np.cumsum(good)[:-1]], np.cumsum(good)]).ravel()
    cf = np.column_stack([np.r_[0, np.cumsum(fp)[:-1]], np.cumsum(fp)]).ravel()
    at = frame_edges[1:]
    good_cum = np.interp(at, xs, cg) - np.interp(w0, xs, cg)
    fp_cum = np.interp(at, xs, cf) - np.interp(w0, xs, cf)

    return {
        "start": str(week["shift_start"].iloc[0]),
        "frames": n,
        "labels": labels,
        "machines": machines,
        "buffers": levels,
        "products": products,
        "good": np.diff(np.r_[0, np.round(good_cum)]).astype(int).tolist(),   # per-frame deltas
        "fp": np.diff(np.r_[0, np.round(fp_cum)]).astype(int).tolist(),
    }


def main() -> None:
    data = {"frameS": FRAME_S, "bufferCap": DEFAULT.buffer_bottles,
            "machines": [m.name for m in DEFAULT.machines], "scenarios": {}}
    for key, (title, change) in SCENARIOS.items():
        d = frames_for(change(DEFAULT))
        d["title"] = title
        data["scenarios"][key] = d
        print(f"{key}: {d['frames']} frames, {sum(d['good']):,} good bottles, "
              f"line OEE {sum(d['fp']) / (d['frames'] * FRAME_S):.1%}")
    html = (ROOT / "replay" / "template.html").read_text()
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    out = ROOT / "docs" / "line.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html.replace("/*__DATA__*/null", blob))
    print(f"Wrote {out} ({out.stat().st_size / 1024:.0f} KB)")


if __name__ == "__main__":
    main()
