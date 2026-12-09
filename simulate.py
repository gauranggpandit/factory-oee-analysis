"""Run the line simulation and write data/event_log.csv, shift_calendar.csv, machine_master.csv."""

import argparse
from pathlib import Path

from linesim.config import DEFAULT, scale_changeovers
from linesim.simulation import simulate
from oee.io import save_inputs

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--weeks", type=int, default=DEFAULT.weeks)
ap.add_argument("--seed", type=int, default=DEFAULT.seed)
ap.add_argument("--changeover-scale", type=float, default=1.0, help="e.g. 0.67 for a SMED scenario")
ap.add_argument("--out", type=Path, default=Path("data"))
args = ap.parse_args()

cfg = scale_changeovers(DEFAULT.scaled(weeks=args.weeks, seed=args.seed), args.changeover_scale)
events, calendar, master = simulate(cfg)
save_inputs(args.out, events, calendar, master)
print(f"Wrote {len(events):,} state intervals for {len(calendar)} shifts to {args.out}/")
