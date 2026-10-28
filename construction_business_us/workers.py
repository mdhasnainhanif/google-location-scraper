"""Multi-worker county sharding."""

from __future__ import annotations

from construction_business_us.counties import County


def shard_counties(counties: list[County], worker_id: int, workers: int) -> list[County]:
    if workers <= 1:
        return counties
    if worker_id < 0 or worker_id >= workers:
        raise ValueError(f"worker_id must be 0..{workers - 1}, got {worker_id}")
    ordered = sorted(counties, key=lambda c: c.name)
    return [c for i, c in enumerate(ordered) if i % workers == worker_id]
