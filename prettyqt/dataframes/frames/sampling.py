"""Column statistics from a sample when most values of a large column are distinct.

Counting the distinct and the most frequent values of a column takes a hash table
over all its values. For a column whose values are nearly all distinct (ids,
measurements, timestamps) that table is as large as the column (4 s and +1 GB at
10M rows) and the "top values" it yields are mostly counts of 1. With `sample=True`,
`describe` of a source therefore counts a random sample first: if most sampled values
are distinct, the top values come from the sample and the distinct count is estimated
(`ColumnStats.sample_size` is set); otherwise the whole column is counted exactly.
"""

import numpy as np


SAMPLE_MIN_ROWS = 1_000_000
"""Columns with fewer rows are always counted exactly."""
SAMPLE_ROWS = 100_000
"""Rows in the sample."""
NEAR_UNIQUE = 0.5
"""Sampled if more than this share of the sampled non-null values is distinct."""
MIN_SAMPLED_VALUES = 0.1
"""Share of `SAMPLE_ROWS` that must be non-null for the sample to be used."""
_HEAVY_COUNT = 10
"""A value seen this often in the sample is frequent ("heavy") in the column."""


def sample_positions(rows: int, size: int | None = None, seed: int = 0) -> np.ndarray:
    """`size` (default `SAMPLE_ROWS`) distinct row positions, sorted, reproducible."""
    size = SAMPLE_ROWS if size is None else size
    rng = np.random.default_rng(seed)
    return np.sort(rng.choice(rows, size=min(size, rows), replace=False, shuffle=False))


def is_near_unique(sample_counts: np.ndarray) -> bool:
    """True if most sampled non-null values are distinct (counts: one per value).

    False if the sample has few non-null values (a mostly null column): they say little
    about the column, and counting its few values exactly is cheap.
    """
    sampled = int(sample_counts.sum())
    return (
        sampled >= MIN_SAMPLED_VALUES * SAMPLE_ROWS
        and len(sample_counts) > NEAR_UNIQUE * sampled
    )


def estimate_distinct(sample_counts: np.ndarray, population: int) -> int:
    """Distinct non-null values of a column, estimated from a sample.

    Args:
        sample_counts: How often each distinct value occurs in the sample.
        population: Non-null values in the whole column.

    Values seen `_HEAVY_COUNT` times or more are frequent: each counts once. For
    the others, the pairs of equal values in the sample give the average number of
    rows per value `c` (a sample of k out of N rows holds about k^2 (c - 1) / 2N
    pairs), and they make up their share of the rows divided by `c`. Exact for
    columns of distinct values; good for evenly repeated values. Never below the
    distinct values of the sample, never above `population`.
    """
    counts = np.asarray(sample_counts, dtype=np.int64)
    sampled = int(counts.sum())
    if sampled == 0:
        return 0
    heavy = counts >= _HEAVY_COUNT
    light_sampled = sampled - int(counts[heavy].sum())
    light_rows = population * light_sampled / sampled
    light = counts[~heavy]
    pairs = int((light * (light - 1)).sum()) // 2
    rows_per_value = 1.0
    if light_sampled > 1:
        rows_per_value += 2 * light_rows * pairs / light_sampled**2
    estimate = int(heavy.sum()) + round(light_rows / rows_per_value)
    return max(len(counts), min(population, estimate))
