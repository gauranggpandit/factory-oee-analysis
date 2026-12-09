"""OEE engine. Reads a machine-state event log and a shift calendar.

It knows nothing about the simulator, so the same code runs on simulated
or real (sensor) data as long as the input follows oee.schema.
"""
