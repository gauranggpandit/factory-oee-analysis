# Packaging line OEE: from machine states to loss decisions

A digitalisation workflow for a bottling line: log every machine's state, calculate OEE, find the bottleneck, rank the losses and put a number on each improvement before spending money on it.

The line is simulated for now (SimPy). The OEE engine only reads a generic state event log, so real sensor data can replace the simulator without changing the analysis.

## Power BI report
Three-page report built in Power BI Desktop on the output tables: Overview, Losses, Decisions.
[View the report (PDF)](factory_oee_powerbi_report.pdf)


## Quick start

```bash
python -m venv .venv && source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python simulate.py      # 8 weeks, 3 shifts, ~7 s -> data/
python analyse.py       # OEE, losses, MTBF/MTTR, bottleneck -> output/
python scenarios.py     # what-if comparison, ~90 s -> output/scenarios.csv
python -m pytest -q     # 6 tests on the OEE maths
python build_site.py    # website -> docs/ (landing page + both replays)
```

## Website

`docs/` is a static site for GitHub Pages (Settings → Pages → branch `main`, folder `/docs`):

- `index.html`: a 30-second summary for recruiters and factory basics from zero (machine states, OEE with a worked example, bottlenecks, waiting time).
- `line.html` replays one simulated week minute by minute: two copies of the line (today, and with the Labeller fixed) with machine states, conveyor levels, live bottle counts and OEE, a week-long state timeline and a plain-language commentary of what is happening. 
- `jobshop.html` replays the real job-shop data (see below).

## The line

Four machines in series with 400-bottle conveyors between them, three products (0.5 L, 1.0 L, 1.5 L water), three 8-hour shifts Monday to Friday, eight weeks.

| Machine | Nameplate (bottles/min, 0.5 L) | Main losses built in |
|---|---|---|
| Filler | 80 | Frequent breakdowns (MTBF 9 h) |
| Capper | 85 | Cap feed jams |
| Labeller | 75 | Slowest, runs at 92% speed, most jams, 35-min changeovers, jams twice as often on 1.5 L |
| Case Packer | 90 | Carton and sealer jams |

Also built in: repairs take 40% longer on the night shift, and reject rates rise for the first batches after a changeover. The analysis is meant to find these without being told.

## Data contract

Three CSV tables, defined in [`oee/schema.py`](oee/schema.py):

- **event_log**: one row per machine state interval (`machine, start, end, state, reason, product, good, reject`). States: `RUN`, `MINOR_STOP`, `DOWN`, `CHANGEOVER`, `STARVED`, `BLOCKED`, `PLANNED_STOP`.
- **shift_calendar**: planned shifts. Time outside it is excluded from OEE.
- **machine_master**: ideal cycle time per machine and product.

Anything that produces these three tables (a PLC, an MQTT feed, a phone accelerometer) can use the engine as is.

## Definitions

| KPI | Formula | Loses to |
|---|---|---|
| Availability | (RUN + MINOR_STOP) / (planned − starved − blocked) | Breakdowns, changeovers |
| Performance | ideal cycle × total count / run time | Minor stops, slow running |
| Quality | good / total | Rejects, start-up scrap |
| OEE | A × P × Q | |
| In-line OEE | fully productive time / planned time | All of the above plus starved and blocked |
| Line OEE | good bottles out × slowest nameplate cycle / planned time | Everything that limits line output |

Starved and blocked time is not the machine's own fault, so machine OEE excludes it, and the in-line figure shows it separately. Minor stops count as a performance loss, the usual six-big-losses convention.

All aggregation sums times and counts first and divides last. Averaging shift percentages gives the wrong total; a test checks this.

**Bottleneck:** active period method (Roser, Nakano and Tanaka, 2001). A machine is active when it is not waiting on a neighbour. The one with the longest average uninterrupted active period constrains the line.

## Results (simulated baseline, seed 42)

| Machine | A | P | Q | OEE | In-line OEE | Mean active period |
|---|---|---|---|---|---|---|
| Filler | 91.0% | 95.7% | 99.7% | 86.8% | 66.3% | 0.5 min |
| Capper | 96.0% | 95.3% | 99.8% | 91.3% | 62.3% | 0.3 min |
| **Labeller** | 93.1% | **81.5%** | 99.6% | **75.6%** | 70.3% | **127 min** |
| Case Packer | 95.0% | 93.5% | 99.9% | 88.8% | 58.5% | 0.3 min |

- **Line OEE 70.2%**, 2.74 million good bottles in 8 weeks.
- **The Labeller is the bottleneck.** Its OEE is lowest, it is almost never starved or blocked, and the line's OEE matches its in-line OEE.
- **The five largest stop reasons cause 40% of all lost stop time**, and four of them are on the Labeller (misfeeds, web breaks, changeovers, fallen bottles).
- **Night repairs take about 40% longer.** Filler repairs average 34 minutes on nights against 24 on days (72 breakdowns). Because the Filler is not the constraint, line OEE on nights is only 0.3 to 2.7 points below the day shifts.

### What-if (mean of 3 seeds)

| Change | Line OEE | Δ | Extra bottles per week |
|---|---|---|---|
| Baseline | 69.9% | | |
| Labeller at full nameplate speed | 74.0% | +4.1 pp | +20,800 |
| SMED on all machines (changeovers −33%) | 73.0% | +3.2 pp | +15,900 |
| Labeller jams halved | 73.1% | +3.2 pp | +16,100 |
| SMED on Labeller only | 71.2% | +1.4 pp | +6,800 |
| Filler reliability doubled | 70.5% | +0.6 pp | +3,300 |

The Filler has four times as many breakdowns as any other machine, yet doubling its reliability gains only 0.6 points because the Labeller limits the line. Effort spent on the Labeller pays back five to seven times more.

SMED on every machine beats SMED on the Labeller alone because the machines change over one after another, so the line stays down until the last one finishes.

## Real data: a precision-parts job shop

The same toolkit applied to a real production log: 4,543 reports from 225 work orders on 31 machines and work centres over January to March 2012 (Levy, 2014, [4TU.ResearchData](https://doi.org/10.4121/uuid:68726926-5ac5-4fab-b873-ee76ea412399)). Download `data.zip` from that page and put `Production_Data.csv` in `data_real/`.

```bash
python analyse_4tu.py           # orders, resources, visits, weekly, event log -> output_real/
python build_site.py            # rebuilds docs/, including the job shop replay
```

Findings:
- **Orders are worked on only 12% of their lead time.** Median lead time is 12.9 days against about 31 hours of work.
- **The longest queues are at Quality Check 1 and Lapping (M1), not at the busiest machines.** Turning & Milling M4 to M6 are 79 to 91% busy, while Lapping is 29% busy but averages 7 waiting orders. Batching, not capacity, drives that queue.
- **Setups take 21 to 48% of busy time on the five main turning and milling machines (M4, M5, M6, M8, M9),** so SMED is the main capacity lever there.
- **M8 Turning & Milling logged 15 of the 53 breakdown reports.** Quality Check 1 caught 512 of the 593 rejected parts.

Data cleaning: 462 reports have a date but no clock time (the system stored midnight and a default 1 h duration, with Span 000:00). They count towards quantities but are excluded from all timing. Waiting time includes any time at outside suppliers, which the log does not record. With no ideal cycle times, the analysis uses utilisation, setup share, breakdowns and quality rather than full OEE.

## Structure

```
linesim/      SimPy model and its parameters (config.py holds every number)
oee/          OEE engine, independent of the simulator
  schema.py   data contract
  engine.py   shift split, loss tree, A/P/Q, MTBF/MTTR, Pareto, bottleneck
  report.py   builds the output tables
jobshop/      loader, cleaning and KPIs for the real job-shop log
tests/        hand-checkable OEE cases plus consistency checks
replay/       HTML templates for the site
docs/         built website (GitHub Pages)
simulate.py, analyse.py, scenarios.py, build_replay.py, analyse_4tu.py, build_jobshop_replay.py, build_site.py
```

## Limitations

- The numbers come from a simulation. They show the method works, not how a real plant performs.
- Material moves in batches of 20 bottles, so short stops are resolved to roughly 15 seconds.
- Breakdowns and repairs use textbook distributions (exponential time between failures, lognormal repair times), not fitted plant data.
