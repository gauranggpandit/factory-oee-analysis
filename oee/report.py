"""Build every output table from the three inputs."""

from __future__ import annotations

from pathlib import Path

import pandas as pd

from . import engine


def build(events: pd.DataFrame, calendar: pd.DataFrame, master: pd.DataFrame) -> dict[str, pd.DataFrame]:
    facts = engine.machine_shift_facts(events, calendar, master)
    bn = engine.bottleneck(events, calendar)
    stops = engine.stop_events(events, calendar)
    order = master.drop_duplicates("machine").set_index("machine")["position"]
    by_machine = engine.summarise(facts, ["machine"]).assign(position=lambda d: d["machine"].map(order))
    return {
        "fact_machine_shift_product": facts,
        "machine_summary": by_machine.sort_values("position"),
        "line_oee_by_shift": engine.line_oee(events, calendar, master),
        "stop_events": stops,
        "stop_pareto": engine.pareto(stops, bottleneck=bn.iloc[0]["machine"]),
        "reliability": engine.reliability(events, calendar),
        "bottleneck": bn,
    }


def save(tables: dict[str, pd.DataFrame], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, df in tables.items():
        df.to_csv(folder / f"{name}.csv", index=False)


def headline(tables: dict[str, pd.DataFrame]) -> str:
    line = tables["line_oee_by_shift"]
    line_oee = line["fully_productive_s"].sum() / line["planned_s"].sum()
    by_shift = line.groupby("shift")[["fully_productive_s", "planned_s"]].sum()
    by_shift = (by_shift["fully_productive_s"] / by_shift["planned_s"]).reindex(["Early", "Late", "Night"])
    m = tables["machine_summary"].set_index("machine")[["availability", "performance", "quality", "oee", "oee_in_line"]]
    bn = tables["bottleneck"].set_index("machine")
    rel = tables["reliability"].set_index("machine")
    par = tables["stop_pareto"].head(5)
    pct = lambda x: f"{x:6.1%}"
    lines = [
        f"Line OEE: {line_oee:.1%}   output: {line['good'].sum():,.0f} good bottles",
        "Line OEE by shift: " + ", ".join(f"{k} {v:.1%}" for k, v in by_shift.items()),
        "",
        "Machine            A       P       Q     OEE  in-line  active-period(min)  MTBF(h)  MTTR(min)",
    ]
    for name, r in m.iterrows():
        lines.append(f"{name:<14}{pct(r.availability)}  {pct(r.performance)}  {pct(r.quality)}  {pct(r.oee)}  "
                     f"{pct(r.oee_in_line)}  {bn.loc[name, 'mean_active_period_min']:14.1f}  "
                     f"{rel.loc[name, 'mtbf_h']:9.1f}  {rel.loc[name, 'mttr_min']:8.1f}")
    lines += ["", f"Bottleneck: {tables['bottleneck'].iloc[0]['machine']}", "", "Top 5 stop reasons (minutes, cumulative share):"]
    for _, r in par.iterrows():
        lines.append(f"  {r.machine:<12} {r.reason:<28} {r.minutes:8.0f}  {r.cum_share:6.1%}")
    return "\n".join(lines)
