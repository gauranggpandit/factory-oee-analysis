"""Calculate OEE, losses, reliability and the bottleneck from data/ and write output/."""

import argparse
from pathlib import Path

from oee import report
from oee.io import load_inputs

ap = argparse.ArgumentParser(description=__doc__)
ap.add_argument("--data", type=Path, default=Path("data"))
ap.add_argument("--out", type=Path, default=Path("output"))
args = ap.parse_args()

tables = report.build(*load_inputs(args.data))
report.save(tables, args.out)
print(report.headline(tables))
print(f"\nWrote {len(tables)} tables to {args.out}/")
