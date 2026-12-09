# OEE project build plan

Goal: one GitHub repo plus one Power BI report that proves you can take raw machine states to a costed improvement decision. Target: about 15 hours in total, with phases 1 and 2 already done.

## Phase 1: Simulation (done)
- SimPy line, 4 machines, 3 products, 3 shifts, 8 weeks. Produces the event log, shift calendar and machine master.
- Your job: read `linesim/simulation.py` until you can explain steps 1 to 7 of the machine loop out loud. Interviewers will ask how the losses are modelled.

## Phase 2: OEE engine (done)
- A/P/Q, in-line OEE, line OEE, MTBF/MTTR (also per shift), stop Pareto, bottleneck by the active period method, what-if scenarios, 6 tests.
- Your job (about 1 h): run all four commands from the README. Change one number in `linesim/config.py` (for example the Capper's MTBF) and predict the effect before you rerun. This is the fastest way to own the code.

## Phase 3: Power BI report (about 3 h, next)
Load from `output/`: `fact_machine_shift_product`, `line_oee_by_shift`, `stop_events`, `stop_pareto`, `bottleneck`, `reliability`, `scenarios`. Add a date table from `shift_start`.

Measures (always ratio of sums):
```
OEE          = DIVIDE(SUM(fact[fully_productive_s]), SUM(fact[available_s]))
Availability = DIVIDE(SUM(fact[run_time_s]), SUM(fact[available_s]))
Performance  = DIVIDE(SUM(fact[ideal_s]), SUM(fact[run_time_s]))
Quality      = DIVIDE(SUM(fact[good]), SUM(fact[good]) + SUM(fact[reject]))
Line OEE     = DIVIDE(SUM(line[fully_productive_s]), SUM(line[planned_s]))
```

Pages:
1. **Overview:** Line OEE trend by day, A/P/Q cards, slicers for machine, shift and product.
2. **Losses:** stop Pareto (bars plus cumulative line), loss waterfall from planned time to fully productive time (unpivot `down_s, changeover_s, external_s, minor_stop_s, speed_loss_s, quality_loss_s`).
3. **Bottleneck and reliability:** active period per machine, starved and blocked shares, MTBF/MTTR, MTTR by shift.
4. **What-if:** scenarios table as bars of extra bottles per week. Headline: Filler fix +0.6 pp against Labeller fixes +3 to 4 pp.

Export one screenshot per page into `docs/` for the README.

## Phase 4: Real data from your phone (about 3 h plus recording)
1. Install phyphox and record "Acceleration (without g)" with the phone taped to something that cycles: washing machine, mixer, 3D printer. Record at least 3 to 4 hours; several sessions are better.
2. Write `adapters/phyphox.py`: rolling RMS of acceleration over 2 s, thresholds for RUN and idle with hysteresis, minimum state length of 10 s, then emit the event log schema. Stops become `DOWN` with reason "Unclassified", or label a few by hand from notes you keep while recording.
3. Write a one-row machine master and a calendar for the recording window, run `analyse.py --data data_real/`.
4. Be honest in the README: availability and stop patterns are real; performance and quality need a part counter, which the phone cannot provide.

## Phase 5: Document like a plant (about 2 h)
- README results section with Power BI screenshots (already drafted).
- One-page A3: background, current state (70% line OEE, Labeller bottleneck), root cause (jams and speed on the Labeller), countermeasures (label magazine and web-splice check, SMED on changeovers), expected gain (+3 to 4 pp, about 16,000 to 21,000 bottles per week), follow-up.

## Phase 6 (optional): OPC UA / MQTT data layer (about 6 to 8 h)
Publish simulated machine states as OPC UA tags (asyncua) or MQTT messages, collect them into InfluxDB, show a live Grafana panel and convert the stored states to the same event log. This adds "OPC UA", "MQTT" and "IT/OT" to the CV honestly. Do it after phases 3 to 5, not before.

## CV bullet (fill in once Power BI is done)
- Built a Python OEE pipeline (SimPy, pandas, Power BI) for a 4-machine packaging line: identified the Labeller as the bottleneck by the active period method and showed that 5 stop reasons cause 40% of lost time; modelled improvements and showed Labeller fixes add 3 to 4 OEE points against 0.6 for the most failure-prone machine.

## Not this project
The Bosch Production Line Performance dataset suits a separate quality analytics project (which stations drive scrap). Keep it out of this repo so each project tells one story.
