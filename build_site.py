"""Build the whole GitHub Pages site in docs/: landing page, bottling line replay, job shop replay."""

import shutil
from pathlib import Path

import build_jobshop_replay
import build_replay

ROOT = Path(__file__).resolve().parent
build_replay.main()
if (ROOT / "data_real" / "Production_Data.csv").exists():
    build_jobshop_replay.main()
else:
    print("data_real/Production_Data.csv missing: skipped the job shop replay")
shutil.copy(ROOT / "replay" / "landing.html", ROOT / "docs" / "index.html")
print("Wrote docs/index.html")
