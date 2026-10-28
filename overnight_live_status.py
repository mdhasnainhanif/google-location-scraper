#!/usr/bin/env python3
"""Live overnight status board (printed by overnight_pipeline.ps1)."""

from __future__ import annotations

import argparse
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "gmaps-output" / "datasets.db"

def parse_query_from_logs(text: str) -> str:
    # Look for google maps search URL fragments
    for line in reversed(text.splitlines()):
        if "/maps/search/" not in line:
            continue
        try:
            start = line.index("/maps/search/") + len("/maps/search/")
            end = line.find("?", start)
            if end < 0:
                end = line.find('"', start)
            frag = line[start:end] if end > start else line[start : start + 120]
            return unquote(frag.replace("+", " ")).strip()
        except Exception:
            continue
    return ""


def fmt_duration(seconds: float) -> str:
    seconds = max(0, int(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}h {m:02d}m"


def board(
    db: Path,
    *,
    dataset: str = "",
    state: str = "",
    container: str = "",
    raw_path: str = "",
    started_iso: str = "",
    query_hint: str = "",
    docker_log_tail: str = "",
) -> None:
    conn = sqlite3.connect(str(db))
    now = datetime.now(timezone.utc)
    elapsed = ""
    eta = ""
    if started_iso:
        try:
            start = datetime.fromisoformat(started_iso.replace("Z", "+00:00"))
            elapsed_s = (now - start).total_seconds()
            elapsed = fmt_duration(elapsed_s)
            # crude ETA from remaining units / completed rate
            done = conn.execute(
                "SELECT COUNT(*) FROM scrape_progress WHERE status='ok'"
            ).fetchone()[0]
            left = conn.execute(
                "SELECT COUNT(*) FROM scrape_progress WHERE status!='ok'"
            ).fetchone()[0]
            if done > 0 and elapsed_s > 60:
                rate = done / elapsed_s
                eta = fmt_duration(left / rate) if rate > 0 else "n/a"
            else:
                eta = "calculating..."
        except Exception:
            elapsed = "?"
            eta = "?"

    fetched = 0
    if raw_path and Path(raw_path).exists():
        try:
            with Path(raw_path).open(encoding="utf-8-sig", errors="ignore") as fh:
                fetched = max(0, sum(1 for _ in fh) - 1)
        except Exception:
            fetched = 0

    q = query_hint or parse_query_from_logs(docker_log_tail)
    county = ""
    if q:
        # "... in Wake County, NC" or "in Raleigh, Wake County NC"
        if " in " in q:
            county = q.split(" in ", 1)[-1].strip()

    print("")
    print("=" * 58)
    print("Current State:")
    print(state or "(idle)")
    print("")
    print("Current County / Area:")
    print(county or "(starting / between queries)")
    print("")
    print("Current Category:")
    print((dataset or "(n/a)").replace("_", " "))
    print("")
    print("Current Query:")
    print(q or "(waiting for scrape activity)")
    print("")
    print("Fetched Places (raw CSV rows):")
    print(fetched)
    print("")
    print("-" * 58)
    print("")
    print("Overall Progress")
    print("")
    ds_rows = conn.execute(
        """
        SELECT dataset FROM scrape_progress
        UNION
        SELECT DISTINCT dataset FROM places
        ORDER BY 1
        """
    ).fetchall()
    for (ds,) in ds_rows:
        label = ds.replace("_", " ").strip().title() or ds
        ok = conn.execute(
            "SELECT COUNT(*) FROM scrape_progress WHERE dataset=? AND status='ok'",
            (ds,),
        ).fetchone()[0]
        places = conn.execute(
            "SELECT COUNT(*) FROM places WHERE dataset=?", (ds,)
        ).fetchone()[0]
        print(f"{label}:")
        print(f"{ok} / 50 states")
        print(f"{places} places")
        print("")
    print("Elapsed Time:")
    print(elapsed or "n/a")
    print("")
    print("Estimated Time Remaining:")
    print(eta or "n/a")
    print("")
    print("Current Status:")
    print("Running..." if (dataset and state) else "Idle / switching...")
    if container:
        print(f"Container: {container}")
    print("=" * 58)
    print("")
    conn.close()


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--db", default=str(DEFAULT_DB))
    p.add_argument("--dataset", default="")
    p.add_argument("--state", default="")
    p.add_argument("--container", default="")
    p.add_argument("--raw", default="")
    p.add_argument("--started-at", default="")
    p.add_argument("--query", default="")
    p.add_argument("--log-tail", default="")
    args = p.parse_args()
    board(
        Path(args.db),
        dataset=args.dataset,
        state=args.state,
        container=args.container,
        raw_path=args.raw,
        started_iso=args.started_at,
        query_hint=args.query,
        docker_log_tail=args.log_tail,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
