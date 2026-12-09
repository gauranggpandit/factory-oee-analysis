"""SimPy model of the line. Produces the event log, calendar and machine master.

Material moves in batches of `batch_size` bottles through bounded buffers.
Each machine logs its state to an interval logger, so the output looks like
what a state-tracking sensor on each machine would record.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterator

import numpy as np
import pandas as pd
import simpy

from oee.schema import BLOCKED, CHANGEOVER, DOWN, EVENT_COLUMNS, MINOR_STOP, PLANNED_STOP, RUN, STARVED
from .calendar import PlanLookup, make_shift_calendar
from .config import DEFAULT, Failure, LineConfig, MachineConfig, Product


@dataclass
class Batch:
    product: str
    qty: int


class IntervalLogger:
    """Merges consecutive identical states into intervals, like an edge-triggered sensor log."""

    def __init__(self) -> None:
        self.rows: list[tuple] = []
        self.current: dict[str, list] = {}

    def set(self, machine: str, t: float, state: str, reason: str = "", product: str = "") -> None:
        cur = self.current.get(machine)
        if cur is not None:
            if (cur[1], cur[2], cur[3]) == (state, reason, product):
                return
            self._emit(machine, cur, t)
        self.current[machine] = [t, state, reason, product, 0, 0]

    def count(self, machine: str, good: int, reject: int) -> None:
        cur = self.current[machine]
        cur[4] += good
        cur[5] += reject

    def _emit(self, machine: str, cur: list, t_end: float) -> None:
        if t_end > cur[0] or cur[4] or cur[5]:
            self.rows.append((machine, cur[0], t_end, cur[1], cur[2], cur[3], cur[4], cur[5]))

    def close(self, t: float) -> None:
        for machine, cur in self.current.items():
            self._emit(machine, cur, t)
        self.current.clear()

    def to_frame(self, t0: pd.Timestamp) -> pd.DataFrame:
        df = pd.DataFrame(self.rows, columns=EVENT_COLUMNS)
        df["start"] = t0 + pd.to_timedelta(df["start"], unit="s")
        df["end"] = t0 + pd.to_timedelta(df["end"], unit="s")
        return df.sort_values(["machine", "start"], kind="stable").reset_index(drop=True)


class Line:
    def __init__(self, cfg: LineConfig):
        self.cfg = cfg
        # Separate random streams per machine and purpose ("common random numbers"),
        # so a what-if run that changes one parameter keeps every other draw identical.
        seeds = np.random.SeedSequence(cfg.seed).spawn(len(cfg.machines) + 1)
        self.order_rng = np.random.default_rng(seeds[0])
        self.streams = [
            {k: np.random.default_rng(ss) for k, ss in zip(("fail", "jam", "quality", "changeover"), sd.spawn(4))}
            for sd in seeds[1:]
        ]
        self.env = simpy.Environment()
        self.calendar = make_shift_calendar(cfg.start, cfg.weeks)
        self.plan = PlanLookup(self.calendar)
        self.log = IntervalLogger()
        self.products = {p.name: p for p in cfg.products}
        cap = max(1, cfg.buffer_bottles // cfg.batch_size)
        self.buffers = [simpy.Store(self.env, capacity=cap) for _ in cfg.machines[:-1]]
        self.buffer_samples: list[tuple] = []  # (t, bottles in each buffer), filled if sampling is on

    # ---- random draws -------------------------------------------------
    @staticmethod
    def _lognormal(rng: np.random.Generator, mean: float, cv: float) -> float:
        sigma2 = math.log(1 + cv * cv)
        return float(rng.lognormal(math.log(mean) - sigma2 / 2, math.sqrt(sigma2)))

    @staticmethod
    def _pick(rng: np.random.Generator, options: tuple[Failure, ...]) -> str:
        w = np.array([o.weight for o in options])
        return options[rng.choice(len(options), p=w / w.sum())].reason

    def _orders(self) -> Iterator[Batch]:
        """Endless stream of batches following a random order sequence."""
        prods = list(self.cfg.products)
        weights = np.array([p.mix_weight for p in prods])
        rng = self.order_rng
        prev = None
        bs = self.cfg.batch_size
        while True:
            choices = [i for i, p in enumerate(prods) if p.name != prev]
            w = weights[choices] / weights[choices].sum()
            p: Product = prods[choices[rng.choice(len(choices), p=w)]]
            size = max(bs, int(rng.gamma(1 / 0.09, p.order_size_mean * 0.09)))
            for _ in range(math.ceil(size / bs)):
                yield Batch(p.name, bs)
            prev = p.name

    # ---- machine process ---------------------------------------------
    def machine(self, idx: int, m: MachineConfig):
        env, log, plan = self.env, self.log, self.plan
        r = self.streams[idx]
        first = idx == 0
        last = idx == len(self.cfg.machines) - 1
        inq = None if first else self.buffers[idx - 1]
        outq = None if last else self.buffers[idx]
        orders = self._orders() if first else None

        product = ""
        run_since_failure = 0.0
        ttf = r["fail"].exponential(m.mtbf_run_h * 3600)
        startup_left = 0

        def wait_for_plan():
            nxt = plan.next_start(env.now)
            log.set(m.name, env.now, PLANNED_STOP, "", product)
            return nxt

        while True:
            # 1. Respect the shift plan.
            if not plan.is_planned(env.now):
                nxt = wait_for_plan()
                if nxt is None:
                    return
                yield env.timeout(nxt - env.now)
                continue

            # 2. Get material.
            if first:
                batch = next(orders)
            else:
                if not inq.items:
                    log.set(m.name, env.now, STARVED, "", product)
                batch = yield inq.get()
                if not plan.is_planned(env.now):
                    nxt = wait_for_plan()
                    if nxt is None:
                        return
                    yield env.timeout(nxt - env.now)

            # 3. Changeover when the product changes.
            if batch.product != product:
                if product:
                    log.set(m.name, env.now, CHANGEOVER, f"Changeover to {batch.product}", batch.product)
                    yield env.timeout(self._lognormal(r["changeover"], m.changeover_min * 60, 0.3))
                    startup_left = m.startup_batches
                product = batch.product

            # 4. Breakdown when accumulated run time reaches the next failure.
            if run_since_failure >= ttf:
                log.set(m.name, env.now, DOWN, self._pick(r["fail"], m.breakdowns), product)
                repair = self._lognormal(r["fail"], m.mttr_min * 60, 0.6)
                if plan.shift_name(env.now) == "Night":
                    repair *= self.cfg.night_repair_factor
                yield env.timeout(repair)
                run_since_failure = 0.0
                ttf = r["fail"].exponential(m.mtbf_run_h * 3600)

            # 5. Minor stop (jam).
            p_jam = m.jam_prob_per_batch * m.product_jam_factor.get(product, 1.0)
            if r["jam"].random() < p_jam:
                log.set(m.name, env.now, MINOR_STOP, self._pick(r["jam"], m.jam_reasons), product)
                yield env.timeout(r["jam"].uniform(m.jam_min_s, m.jam_max_s))

            # 6. Produce the batch at actual (not nameplate) speed.
            log.set(m.name, env.now, RUN, "", product)
            rate_bps = m.ideal_rate_bpm * self.products[product].speed_factor * m.actual_speed / 60
            cycle = batch.qty / rate_bps
            yield env.timeout(cycle)
            run_since_failure += cycle
            rate = m.startup_reject_rate if startup_left > 0 else m.reject_rate
            startup_left = max(0, startup_left - 1)
            reject = int(r["quality"].binomial(batch.qty, rate))
            good = batch.qty - reject
            log.count(m.name, good, reject)

            # 7. Pass good bottles downstream.
            if outq is not None and good > 0:
                if len(outq.items) >= outq.capacity:
                    log.set(m.name, env.now, BLOCKED, "", product)
                yield outq.put(Batch(product, good))

    def buffer_sampler(self, every_s: float):
        """Record conveyor fill levels at a fixed interval (used by the replay page)."""
        while True:
            self.buffer_samples.append((self.env.now, *(sum(b.qty for b in q.items) for q in self.buffers)))
            yield self.env.timeout(every_s)

    def run(self, sample_buffers_s: float | None = None) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
        for i, m in enumerate(self.cfg.machines):
            self.env.process(self.machine(i, m))
        if sample_buffers_s:
            self.env.process(self.buffer_sampler(sample_buffers_s))
        self.env.run(until=self.plan.horizon)
        self.log.close(self.env.now)
        events = self.log.to_frame(self.calendar["shift_start"].iloc[0])
        return events, self.calendar, self.machine_master()

    def machine_master(self) -> pd.DataFrame:
        rows = []
        for pos, m in enumerate(self.cfg.machines, start=1):
            for p in self.cfg.products:
                rows.append((m.name, pos, p.name, 60 / (m.ideal_rate_bpm * p.speed_factor)))
        return pd.DataFrame(rows, columns=["machine", "position", "product", "ideal_cycle_s"])


def simulate(cfg: LineConfig = DEFAULT) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Run the line. Returns (event_log, shift_calendar, machine_master)."""
    return Line(cfg).run()
