"""Data contract shared by the simulator, future sensor adapters and the engine.

Event log: one row per state interval of one machine.

    machine     str       e.g. "Filler"
    start       datetime  interval start (inclusive)
    end         datetime  interval end (exclusive)
    state       str       one of STATES
    reason      str       reason code, "" if none
    product     str       SKU being run, "" if unknown
    good        int       good units produced in the interval (RUN only)
    reject      int       rejected units produced in the interval (RUN only)

Shift calendar: one row per planned shift.

    shift_start datetime
    shift_end   datetime
    shift       str       "Early" | "Late" | "Night"

Machine master: one row per machine.

    machine          str
    position         int    order in the line, 1 = first
    product          str
    ideal_cycle_s    float  nameplate seconds per unit for that product
"""

RUN = "RUN"                # producing (includes slow running)
MINOR_STOP = "MINOR_STOP"  # short jam, counted as a performance loss
DOWN = "DOWN"              # breakdown, availability loss
CHANGEOVER = "CHANGEOVER"  # product change, availability loss
STARVED = "STARVED"        # waiting for upstream, not the machine's fault
BLOCKED = "BLOCKED"        # waiting for downstream space, not the machine's fault
PLANNED_STOP = "PLANNED_STOP"  # outside the shift plan, excluded from OEE

STATES = [RUN, MINOR_STOP, DOWN, CHANGEOVER, STARVED, BLOCKED, PLANNED_STOP]

# States in which the machine itself is the constraint (used for bottleneck detection).
ACTIVE_STATES = {RUN, MINOR_STOP, DOWN, CHANGEOVER}

EVENT_COLUMNS = ["machine", "start", "end", "state", "reason", "product", "good", "reject"]
