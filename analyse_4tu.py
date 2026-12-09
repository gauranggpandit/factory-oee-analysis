"""Analyse the real job-shop log (4TU, Levy 2014). Writes output_real/.

Download data.zip from https://doi.org/10.4121/uuid:68726926-5ac5-4fab-b873-ee76ea412399
and put Production_Data.csv in data_real/.
"""

import argparse
from pathlib import Path

from jobshop import analysis
from jobshop.load import load, to_event_log, visits

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--data", type=Path, default=Path("data_real/Production_Data.csv"))
ap.add_argument("--out", type=Path, default=Path("output_real"))
args = ap.parse_args()

d, report = load(args.data)
v = visits(d)
o = analysis.orders(d, v)
r = analysis.resources(d, v)
args.out.mkdir(exist_ok=True)
o.to_csv(args.out / "orders.csv", index=False)
r.to_csv(args.out / "resources.csv", index=False)
v.to_csv(args.out / "visits.csv", index=False)
analysis.weekly(o).to_csv(args.out / "weekly.csv", index=False)
to_event_log(d).to_csv(args.out / "event_log.csv", index=False)
print(analysis.headline(o, r, report))
print(f"\nWrote 5 tables to {args.out}/")
