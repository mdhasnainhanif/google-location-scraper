#!/usr/bin/env python3
"""
SQLite store for scraped places + pipeline progress.

DB path default: gmaps-output/datasets.db

Usage:
  python db_store.py init
  python db_store.py import-csv --dataset my_dataset --state AK path/to/clean.csv
  python db_store.py set-progress --dataset my_dataset --state AK --status ok --raw 100 --clean 80
  python db_store.py status
"""

from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEFAULT_DB = ROOT / "gmaps-output" / "datasets.db"
CHECKPOINT = ROOT / "gmaps-output" / "pipeline_checkpoint.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS places (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset TEXT NOT NULL,
    state_abbr TEXT NOT NULL,
    place_id TEXT,
    cid TEXT,
    title TEXT,
    category TEXT,
    address TEXT,
    phone TEXT,
    website TEXT,
    link TEXT,
    latitude TEXT,
    longitude TEXT,
    review_rating TEXT,
    review_count TEXT,
    status TEXT,
    imported_at TEXT NOT NULL,
    UNIQUE(dataset, place_id)
);

CREATE INDEX IF NOT EXISTS idx_places_dataset_state ON places(dataset, state_abbr);
CREATE INDEX IF NOT EXISTS idx_places_dataset ON places(dataset);

CREATE TABLE IF NOT EXISTS scrape_progress (
    dataset TEXT NOT NULL,
    state_abbr TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    raw_rows INTEGER DEFAULT 0,
    clean_rows INTEGER DEFAULT 0,
    attempts INTEGER DEFAULT 0,
    last_error TEXT,
    updated_at TEXT NOT NULL,
    PRIMARY KEY(dataset, state_abbr)
);
"""


def connect(db_path: Path) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.executescript(SCHEMA)
    return conn


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def import_csv(conn: sqlite3.Connection, dataset: str, state: str, csv_path: Path) -> int:
    if not csv_path.exists():
        raise FileNotFoundError(csv_path)
    inserted = 0
    skipped = 0
    with csv_path.open(newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        for row in reader:
            place_id = (row.get("place_id") or "").strip()
            if not place_id:
                # synthetic key so we still store unique-ish rows
                place_id = f"synth:{(row.get('title') or '')}|{(row.get('address') or '')}"
            try:
                conn.execute(
                    """
                    INSERT INTO places (
                        dataset, state_abbr, place_id, cid, title, category, address,
                        phone, website, link, latitude, longitude, review_rating,
                        review_count, status, imported_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    ON CONFLICT(dataset, place_id) DO UPDATE SET
                        title=excluded.title,
                        category=excluded.category,
                        address=excluded.address,
                        phone=excluded.phone,
                        website=excluded.website,
                        link=excluded.link,
                        latitude=excluded.latitude,
                        longitude=excluded.longitude,
                        review_rating=excluded.review_rating,
                        review_count=excluded.review_count,
                        status=excluded.status,
                        imported_at=excluded.imported_at
                    """,
                    (
                        dataset,
                        state.upper(),
                        place_id,
                        (row.get("cid") or "").strip(),
                        (row.get("title") or "").strip(),
                        (row.get("category") or "").strip(),
                        (row.get("address") or "").strip(),
                        (row.get("phone") or "").strip(),
                        (row.get("website") or "").strip(),
                        (row.get("link") or "").strip(),
                        (row.get("latitude") or "").strip(),
                        (row.get("longitude") or "").strip(),
                        (row.get("review_rating") or "").strip(),
                        (row.get("review_count") or "").strip(),
                        (row.get("status") or "").strip(),
                        now(),
                    ),
                )
                inserted += 1
            except sqlite3.Error:
                skipped += 1
    conn.commit()
    return inserted


def set_progress(
    conn: sqlite3.Connection,
    dataset: str,
    state: str,
    status: str,
    raw_rows: int = 0,
    clean_rows: int = 0,
    error: str | None = None,
) -> None:
    cur = conn.execute(
        "SELECT attempts FROM scrape_progress WHERE dataset=? AND state_abbr=?",
        (dataset, state.upper()),
    )
    row = cur.fetchone()
    attempts = (row[0] if row else 0) + (1 if status in ("ok", "failed", "running") else 0)
    if status == "running" and row:
        attempts = row[0]  # don't bump on re-entry to running
    if status == "pending":
        attempts = row[0] if row else 0

    conn.execute(
        """
        INSERT INTO scrape_progress (
            dataset, state_abbr, status, raw_rows, clean_rows, attempts, last_error, updated_at
        ) VALUES (?,?,?,?,?,?,?,?)
        ON CONFLICT(dataset, state_abbr) DO UPDATE SET
            status=excluded.status,
            raw_rows=excluded.raw_rows,
            clean_rows=excluded.clean_rows,
            attempts=CASE
                WHEN excluded.status IN ('ok','failed') THEN scrape_progress.attempts + 1
                ELSE scrape_progress.attempts
            END,
            last_error=excluded.last_error,
            updated_at=excluded.updated_at
        """,
        (dataset, state.upper(), status, raw_rows, clean_rows, attempts, error, now()),
    )
    conn.commit()


def sync_checkpoint(conn: sqlite3.Connection, path: Path = CHECKPOINT) -> None:
    rows = conn.execute(
        "SELECT dataset, state_abbr, status, raw_rows, clean_rows, attempts, last_error, updated_at "
        "FROM scrape_progress ORDER BY dataset, state_abbr"
    ).fetchall()
    data = {
        "updated_at": now(),
        "units": [
            {
                "dataset": r[0],
                "state": r[1],
                "status": r[2],
                "raw_rows": r[3],
                "clean_rows": r[4],
                "attempts": r[5],
                "last_error": r[6],
                "updated_at": r[7],
            }
            for r in rows
        ],
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")


def print_status(conn: sqlite3.Connection) -> None:
    print("=== Progress by dataset ===")
    ds_rows = conn.execute(
        """
        SELECT dataset FROM scrape_progress
        UNION
        SELECT DISTINCT dataset FROM places
        ORDER BY 1
        """
    ).fetchall()
    if not ds_rows:
        print("  (no datasets yet)")
        return
    for (ds,) in ds_rows:
        rows = conn.execute(
            "SELECT status, COUNT(*) FROM scrape_progress WHERE dataset=? GROUP BY status",
            (ds,),
        ).fetchall()
        places = conn.execute(
            "SELECT COUNT(*) FROM places WHERE dataset=?", (ds,)
        ).fetchone()[0]
        summary = {r[0]: r[1] for r in rows}
        print(f"  {ds}: places={places}  progress={summary or '{}'}")


def reset_dataset_progress(
    conn: sqlite3.Connection,
    dataset: str,
    *,
    reset_attempts: bool = True,
) -> int:
    """Mark all units for a dataset as pending so overnight re-scrapes them."""
    if reset_attempts:
        cur = conn.execute(
            """
            UPDATE scrape_progress
            SET status='pending', attempts=0, last_error=NULL, updated_at=?
            WHERE dataset=?
            """,
            (now(), dataset),
        )
    else:
        cur = conn.execute(
            """
            UPDATE scrape_progress
            SET status='pending', last_error=NULL, updated_at=?
            WHERE dataset=?
            """,
            (now(), dataset),
        )
    conn.commit()
    return cur.rowcount


def print_final_summary(conn: sqlite3.Connection, started_at: str | None = None) -> None:
    """Print end-of-run coverage report."""
    print("")
    print("=" * 58)
    print("FINAL OVERNIGHT SUMMARY")
    print("=" * 58)
    failed_states: list[str] = []
    ds_rows = conn.execute(
        """
        SELECT dataset FROM scrape_progress
        UNION
        SELECT DISTINCT dataset FROM places
        ORDER BY 1
        """
    ).fetchall()
    if not ds_rows:
        print("  (no datasets recorded)")
        print("")
        print("=" * 58)
        return
    for (ds,) in ds_rows:
        label = ds.replace("_", " ").strip().title() or ds
        places = conn.execute(
            "SELECT COUNT(*) FROM places WHERE dataset=?", (ds,)
        ).fetchone()[0]
        ok = conn.execute(
            "SELECT COALESCE(SUM(clean_rows),0), COALESCE(SUM(raw_rows),0) "
            "FROM scrape_progress WHERE dataset=? AND status='ok'",
            (ds,),
        ).fetchone()
        clean_sum, raw_sum = int(ok[0] or 0), int(ok[1] or 0)
        dupes = max(0, raw_sum - clean_sum)
        n_ok = conn.execute(
            "SELECT COUNT(*) FROM scrape_progress WHERE dataset=? AND status='ok'",
            (ds,),
        ).fetchone()[0]
        n_fail = conn.execute(
            "SELECT COUNT(*) FROM scrape_progress WHERE dataset=? AND status='failed'",
            (ds,),
        ).fetchone()[0]
        fails = conn.execute(
            "SELECT state_abbr FROM scrape_progress WHERE dataset=? AND status='failed'",
            (ds,),
        ).fetchall()
        for (st,) in fails:
            failed_states.append(f"{ds}/{st}")
        print("")
        print(label)
        print("-" * len(label))
        print(f"Total Places (raw sum):   {raw_sum}")
        print(f"Unique Places (DB):       {places}")
        print(f"Unique Places (clean sum):{clean_sum}")
        print(f"Duplicates Removed:       {dupes}")
        print(f"States OK / Failed:       {n_ok} / {n_fail}")
    print("")
    print("Failed Counties/States")
    print("----------------------")
    if failed_states:
        for item in failed_states:
            print(f"  {item}")
    else:
        print("  (none)")
    total_units = conn.execute("SELECT COUNT(*) FROM scrape_progress").fetchone()[0]
    ok_units = conn.execute(
        "SELECT COUNT(*) FROM scrape_progress WHERE status='ok'"
    ).fetchone()[0]
    rate = (100.0 * ok_units / total_units) if total_units else 0.0
    print("")
    print(f"Success Rate: {rate:.1f}% ({ok_units}/{total_units} units)")
    if started_at:
        print(f"Started At:   {started_at}")
    print(f"Finished At:  {now()}")
    print("=" * 58)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", default=str(DEFAULT_DB))
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("init")
    p_imp = sub.add_parser("import-csv")
    p_imp.add_argument("--dataset", required=True)
    p_imp.add_argument("--state", required=True)
    p_imp.add_argument("csv_path")

    p_set = sub.add_parser("set-progress")
    p_set.add_argument("--dataset", required=True)
    p_set.add_argument("--state", required=True)
    p_set.add_argument("--status", required=True)
    p_set.add_argument("--raw", type=int, default=0)
    p_set.add_argument("--clean", type=int, default=0)
    p_set.add_argument("--error", default=None)

    sub.add_parser("status")
    sub.add_parser("checkpoint")

    p_reset = sub.add_parser("reset-dataset")
    p_reset.add_argument("--dataset", required=True)
    p_reset.add_argument(
        "--keep-attempts",
        action="store_true",
        help="Do not zero attempt counters",
    )

    p_sum = sub.add_parser("final-summary")
    p_sum.add_argument("--started-at", default=None)

    args = parser.parse_args()
    conn = connect(Path(args.db))

    if args.cmd == "init":
        sync_checkpoint(conn)
        print(f"Initialized {args.db}")
        return 0

    if args.cmd == "import-csv":
        n = import_csv(conn, args.dataset, args.state, Path(args.csv_path))
        sync_checkpoint(conn)
        print(f"Upserted/imported ~{n} rows from {args.csv_path}")
        return 0

    if args.cmd == "set-progress":
        set_progress(conn, args.dataset, args.state, args.status, args.raw, args.clean, args.error)
        sync_checkpoint(conn)
        print(f"Progress {args.dataset}/{args.state} -> {args.status}")
        return 0

    if args.cmd == "status":
        print_status(conn)
        return 0

    if args.cmd == "checkpoint":
        sync_checkpoint(conn)
        print(f"Wrote {CHECKPOINT}")
        return 0

    if args.cmd == "reset-dataset":
        n = reset_dataset_progress(
            conn, args.dataset, reset_attempts=not args.keep_attempts
        )
        sync_checkpoint(conn)
        print(f"Reset {n} progress rows for {args.dataset} -> pending")
        return 0

    if args.cmd == "final-summary":
        print_final_summary(conn, args.started_at)
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
