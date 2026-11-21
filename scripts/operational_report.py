from __future__ import annotations

import argparse
import csv
import json
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from backend.billing import LOCAL_TZ
from backend.config import DB_PATH, REPORT_DIR


def _local_day(value, naive_zone=LOCAL_TZ):
    if pd.isna(value):
        return None
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    if stamp.tzinfo is None:
        stamp = stamp.replace(tzinfo=naive_zone)
    return stamp.astimezone(LOCAL_TZ).date().isoformat()


def build_daily_report(df: pd.DataFrame, events: pd.DataFrame | None = None) -> list[dict]:
    if df is None or df.empty or "entry_time" not in df:
        return []
    metrics = ["entries"]
    if "exit_time" in df or "departed_at" in df:
        metrics.append("exits")
    if "match_result" in df:
        metrics.append("mismatches")
    if {"entry_manual_override", "exit_manual_override"}.intersection(df.columns):
        metrics.append("manual_overrides")
    if "review_required" in df:
        metrics.append("reviews")
    days = {}

    def count(day, metric, condition=True):
        if day and condition and metric in metrics:
            row = days.setdefault(day, dict.fromkeys(metrics, 0))
            row[metric] += 1

    recorded = set()
    tickets = df.fillna("").to_dict("records")
    known = {ticket.get("ticket_id") for ticket in tickets}
    if events is not None:
        for event in events.itertuples(index=False):
            if event.ticket_id not in known or event.event_type not in {
                "VEHICLE_ENTRY",
                "VEHICLE_EXIT",
            }:
                continue
            # SQLite CURRENT_TIMESTAMP in old event rows was UTC, unlike legacy ticket times.
            day = _local_day(event.created_at, naive_zone=timezone.utc)
            if not day or not event.details_json:
                continue
            try:
                details = json.loads(event.details_json)
            except (TypeError, ValueError):
                continue
            if not isinstance(details, dict):
                continue
            for field, metric in (
                ("manual_override", "manual_overrides"),
                ("review_reason", "reviews"),
                ("match_result", "mismatches"),
            ):
                if field in details:
                    recorded.add((event.ticket_id, event.event_type, metric))
                    count(
                        day,
                        metric,
                        details[field] == "MISMATCH"
                        if field == "match_result"
                        else bool(details[field]),
                    )

    for ticket in tickets:
        entry = _local_day(ticket["entry_time"])
        check = _local_day(ticket.get("exit_time"))
        departed = _local_day(ticket.get("departed_at"))
        if not departed and not ticket.get("rfid_uid"):
            completed = (
                ticket.get("status") == "COMPLETED"
                if "status" in ticket
                else ticket.get("match_result") not in {"MISMATCH", "RESOLVED_REJECTED"}
            )
            departed = check if completed else None
        count(entry, "entries")
        count(departed, "exits")
        key = ticket.get("ticket_id")
        for phase, day, metric, value in (
            ("VEHICLE_ENTRY", entry, "manual_overrides", ticket.get("entry_manual_override")),
            ("VEHICLE_EXIT", check, "manual_overrides", ticket.get("exit_manual_override")),
            ("VEHICLE_EXIT", check, "mismatches", ticket.get("match_result") == "MISMATCH"),
            (
                "VEHICLE_EXIT" if check else "VEHICLE_ENTRY",
                check or entry,
                "reviews",
                ticket.get("review_required"),
            ),
        ):
            if (key, phase, metric) not in recorded:
                count(day, metric, value)
    return [{"date": day, **days[day]} for day in sorted(days)]


def _with_demo_cash(conn, rows):
    # Attribute receipts to the day of collection and reversals to the day applied.
    by_day = {r["date"]: r for r in rows}
    columns = ("cash_recorded", "cash_voided", "cash_refunded", "net_cash_receipts")
    empty = {key: 0 for key in (rows[0] if rows else {"entries": 0, "exits": 0}) if key != "date"}
    for row in rows:
        row.update(dict.fromkeys(columns, 0))
    movements = conn.execute("""SELECT paid_at,amount,'cash_recorded' FROM parking_payments WHERE method='cash'
        UNION ALL SELECT json_extract(archived_receipt,'$.paid_at'),amount,'cash_recorded'
        FROM demo_corrections WHERE status='DONE' AND archived_receipt IS NOT NULL
        UNION ALL SELECT applied_at,amount,CASE kind WHEN 'refund_cash' THEN 'cash_refunded' ELSE 'cash_voided' END
        FROM demo_corrections WHERE status='DONE' AND kind IN ('refund_cash','void_cash')""")
    for stamp, amount, metric in movements:
        day = _local_day(stamp)
        if day:
            row = by_day.setdefault(day, {"date": day, **empty, **dict.fromkeys(columns, 0)})
            row[metric] += amount
            row["net_cash_receipts"] += amount if metric == "cash_recorded" else -amount
    return [by_day[d] for d in sorted(by_day)]


def read_daily_report():
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("BEGIN")
        tickets = pd.read_sql_query("SELECT * FROM parking_logs", conn)
        has_events = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='parking_events'"
        ).fetchone()
        events = (
            pd.read_sql_query(
                "SELECT ticket_id,event_type,details_json,created_at FROM parking_events WHERE event_type IN ('VEHICLE_ENTRY','VEHICLE_EXIT')",
                conn,
            )
            if has_events
            else None
        )
        rows = build_daily_report(tickets, events)
        if conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='demo_corrections'"
        ).fetchone():
            return _with_demo_cash(conn, rows)
        return rows


def write_report_csv(rows: list[dict], output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not rows:
        output_path.write_text("date,entries\n", encoding="utf-8")
        return output_path
    fieldnames = list(rows[0].keys())
    with open(output_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    return output_path


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Generate a daily operational report from parking logs."
    )
    parser.add_argument(
        "--out", help="Output CSV path (default: reports/daily-report-<timestamp>.csv)"
    )
    args = parser.parse_args()

    rows = read_daily_report()
    if not rows:
        print("No parking logs to report.")
        return 0

    output = (
        Path(args.out)
        if args.out
        else (REPORT_DIR / f"daily-report-{datetime.now().strftime('%Y%m%d')}.csv")
    )
    write_report_csv(rows, output)
    print(f"Report written to {output} ({len(rows)} day(s))")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
