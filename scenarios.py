"""What-if runs: change one thing on the line and compare line OEE and output with the baseline.

Each scenario reuses the same random streams (common random numbers), so the
difference comes from the change, not from luck. Results are averaged over seeds.
"""

import argparse

import pandas as pd

from linesim.config import DEFAULT, scale_changeovers, with_machine
from linesim.simulation import simulate
from oee import engine


def labeller(cfg, **kw):
    return with_machine(cfg, "Labeller", **kw)


def filler(cfg, **kw):
    return with_machine(cfg, "Filler", **kw)


SCENARIOS = {
    "Baseline": lambda c: c,
    "SMED on all machines (changeovers -33%)": lambda c: scale_changeovers(c, 0.67),
    "SMED on Labeller only (35 -> 23 min)": lambda c: labeller(c, changeover_min=23),
    "Filler reliability x2 (MTBF 9 -> 18 h)": lambda c: filler(c, mtbf_run_h=18),
    "Labeller jams halved": lambda c: labeller(c, jam_prob_per_batch=0.01),
    "Labeller at full nameplate speed": lambda c: labeller(c, actual_speed=1.0),
}

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--seeds", type=int, default=3)
ap.add_argument("--weeks", type=int, default=DEFAULT.weeks)
args = ap.parse_args()

rows = []
for name, change in SCENARIOS.items():
    for seed in range(args.seeds):
        cfg = change(DEFAULT.scaled(seed=seed, weeks=args.weeks))
        events, calendar, master = simulate(cfg)
        line = engine.line_oee(events, calendar, master)
        rows.append((name, seed, line["fully_productive_s"].sum() / line["planned_s"].sum(), line["good"].sum()))

res = pd.DataFrame(rows, columns=["scenario", "seed", "line_oee", "good"])
summary = res.groupby("scenario", sort=False).agg(line_oee=("line_oee", "mean"), good=("good", "mean"))
base = summary.iloc[0]
summary["delta_pp"] = (summary["line_oee"] - base["line_oee"]) * 100
summary["extra_bottles_per_week"] = (summary["good"] - base["good"]) / args.weeks
pd.set_option("display.width", 140)
print(summary.round({"line_oee": 3, "delta_pp": 1, "good": 0, "extra_bottles_per_week": 0}).to_string())
summary.to_csv("output/scenarios.csv")
