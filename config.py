"""Frozen pilot identifiers and study partitions."""

PILOT_CIKS = frozenset(
    {"0000021665", "0000732712", "0000909832", "0000040545", "0001418091"}
)
BOOTSTRAP_SEED = 1729
HOLDOUT_MONTHS = tuple(f"{y}-{m:02d}" for y in range(2021, 2026) for m in range(1, 13))
