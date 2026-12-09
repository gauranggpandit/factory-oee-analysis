"""Line parameters. Every number that shapes the result lives here.

The defaults build in a few "hidden truths" that the OEE analysis should
rediscover without being told:

1. The Labeller is the bottleneck: lowest nameplate speed, runs below it,
   jams most and has the longest changeovers.
2. The Filler breaks down most often, but it is not the constraint, so
   fixing it barely moves line output.
3. Night shift repairs take about 40% longer (thin maintenance cover).
4. The 1.5 L product jams the Labeller about twice as often.
5. Reject rates spike for the first batches after a changeover.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace


@dataclass(frozen=True)
class Product:
    name: str
    speed_factor: float   # multiplies the machine's base ideal rate (bigger bottle = slower)
    order_size_mean: int  # bottles per order
    mix_weight: float     # share of orders


@dataclass(frozen=True)
class Failure:
    reason: str
    weight: float


@dataclass(frozen=True)
class MachineConfig:
    name: str
    ideal_rate_bpm: float          # nameplate bottles per minute for speed_factor 1.0
    actual_speed: float            # fraction of nameplate the machine really runs at
    mtbf_run_h: float              # mean run hours between breakdowns
    mttr_min: float                # mean repair minutes
    breakdowns: tuple[Failure, ...]
    jam_prob_per_batch: float      # chance of a minor stop per batch
    jam_reasons: tuple[Failure, ...]
    jam_min_s: float = 30
    jam_max_s: float = 180
    changeover_min: float = 15     # mean changeover minutes
    reject_rate: float = 0.002     # steady-state reject share
    startup_reject_rate: float = 0.03
    startup_batches: int = 10      # batches after a changeover with elevated rejects
    product_jam_factor: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class LineConfig:
    start: str = "2026-01-05 06:00"     # a Monday
    weeks: int = 8
    batch_size: int = 20                # bottles moved per simulated step
    buffer_bottles: int = 400           # capacity of each inter-machine conveyor
    night_repair_factor: float = 1.4
    seed: int = 42
    products: tuple[Product, ...] = ()
    machines: tuple[MachineConfig, ...] = ()

    def scaled(self, **changes) -> "LineConfig":
        return replace(self, **changes)


PRODUCTS = (
    Product("Water 0.5L", speed_factor=1.00, order_size_mean=40_000, mix_weight=0.5),
    Product("Water 1.0L", speed_factor=0.85, order_size_mean=25_000, mix_weight=0.3),
    Product("Water 1.5L", speed_factor=0.70, order_size_mean=15_000, mix_weight=0.2),
)

MACHINES = (
    MachineConfig(
        name="Filler",
        ideal_rate_bpm=80, actual_speed=0.98,
        mtbf_run_h=9, mttr_min=25,
        breakdowns=(Failure("Filling valve leak", 0.5), Failure("Level sensor fault", 0.3),
                    Failure("CIP pump fault", 0.2)),
        jam_prob_per_batch=0.004,
        jam_reasons=(Failure("Bottle infeed jam", 1.0),),
        changeover_min=20, reject_rate=0.003, startup_reject_rate=0.02,
    ),
    MachineConfig(
        name="Capper",
        ideal_rate_bpm=85, actual_speed=0.99,
        mtbf_run_h=30, mttr_min=20,
        breakdowns=(Failure("Torque head failure", 0.6), Failure("Cap chute sensor", 0.4)),
        jam_prob_per_batch=0.006,
        jam_reasons=(Failure("Cap feed jam", 0.7), Failure("Crooked cap", 0.3)),
        changeover_min=12, reject_rate=0.002,
    ),
    MachineConfig(
        name="Labeller",
        ideal_rate_bpm=75, actual_speed=0.92,
        mtbf_run_h=40, mttr_min=35,
        breakdowns=(Failure("Glue unit fault", 0.5), Failure("Vacuum drum fault", 0.5)),
        jam_prob_per_batch=0.02,
        jam_reasons=(Failure("Label web break", 0.4), Failure("Label misfeed", 0.4),
                     Failure("Bottle fallen at starwheel", 0.2)),
        changeover_min=35, reject_rate=0.004, startup_reject_rate=0.05,
        product_jam_factor={"Water 1.5L": 2.0},
    ),
    MachineConfig(
        name="Case Packer",
        ideal_rate_bpm=90, actual_speed=0.97,
        mtbf_run_h=25, mttr_min=20,
        breakdowns=(Failure("Carton erector fault", 0.6), Failure("Gripper fault", 0.4)),
        jam_prob_per_batch=0.005,
        jam_reasons=(Failure("Carton magazine empty", 0.5), Failure("Case jam at sealer", 0.5)),
        changeover_min=15, reject_rate=0.001,
    ),
)

DEFAULT = LineConfig(products=PRODUCTS, machines=MACHINES)


def with_machine(cfg: LineConfig, name: str, **changes) -> LineConfig:
    """Return a copy of cfg with one machine's parameters changed (for what-if runs)."""
    machines = tuple(replace(m, **changes) if m.name == name else m for m in cfg.machines)
    return replace(cfg, machines=machines)


def scale_changeovers(cfg: LineConfig, factor: float) -> LineConfig:
    """Scale every changeover time, e.g. 0.67 for a SMED project cutting a third."""
    machines = tuple(replace(m, changeover_min=m.changeover_min * factor) for m in cfg.machines)
    return replace(cfg, machines=machines)
