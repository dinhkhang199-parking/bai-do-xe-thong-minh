import csv
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import pandas as pd

from backend.db import fetch_logs, init_db
from scripts.operational_report import build_daily_report, write_report_csv


def test_build_daily_report_counts_metrics():
    df = pd.DataFrame(
        [
            {
                "ticket_id": "T1",
                "entry_time": "2026-04-25 08:00:00",
                "exit_time": "2026-04-25 10:00:00",
                "match_result": "MATCH",
                "entry_manual_override": 0,
                "exit_manual_override": 0,
                "review_required": 0,
            },
            {
                "ticket_id": "T2",
                "entry_time": "2026-04-25 11:00:00",
                "exit_time": None,
                "match_result": None,
                "entry_manual_override": 1,
                "exit_manual_override": 0,
                "review_required": 0,
            },
            {
                "ticket_id": "T3",
                "entry_time": "2026-04-26 09:00:00",
                "exit_time": "2026-04-26 11:00:00",
                "match_result": "MISMATCH",
                "entry_manual_override": 0,
                "exit_manual_override": 1,
                "review_required": 1,
            },
        ]
    )

    rows = build_daily_report(df)

    by_date = {row["date"]: row for row in rows}
    assert by_date["2026-04-25"]["entries"] == 2
    assert by_date["2026-04-25"]["exits"] == 1
    assert by_date["2026-04-25"]["manual_overrides"] == 1
    assert by_date["2026-04-26"]["entries"] == 1
    assert by_date["2026-04-26"]["mismatches"] == 1
    assert by_date["2026-04-26"]["reviews"] == 1


def test_build_daily_report_empty():
    assert build_daily_report(pd.DataFrame()) == []


def test_overnight_incident_uses_time_of_check_even_without_departure():
    tickets = pd.DataFrame(
        [
            {
                "entry_time": "2026-11-20 22:50:00",
                "exit_time": "2026-11-20T17:05:00Z",
                "departed_at": None,
                "status": "NEEDS_REVIEW",
                "match_result": "MISMATCH",
                "review_required": 1,
                "entry_manual_override": 1,
                "exit_manual_override": 1,
            }
        ]
    )
    assert build_daily_report(tickets) == [
        {
            "date": "2026-11-20",
            "entries": 1,
            "exits": 0,
            "mismatches": 0,
            "manual_overrides": 1,
            "reviews": 0,
        },
        {
            "date": "2026-11-21",
            "entries": 0,
            "exits": 0,
            "mismatches": 1,
            "manual_overrides": 1,
            "reviews": 1,
        },
    ]


def test_midnight_and_departures_are_counted_on_the_local_day_of_passage():
    frame = pd.DataFrame(
        [
            ("2026-11-20 22:50", "2026-11-20 23:58", "2026-11-20T17:04:00Z", "COMPLETED", "A1"),
            ("2026-11-20 22:51", "2026-11-21 01:00", None, "NEEDS_REVIEW", "A2"),
            ("2026-11-20 22:52", "2026-11-21 01:05", None, "EXIT_APPROVED", "A3"),
            ("2026-11-20 22:53", "2026-11-21 02:10", None, "COMPLETED", None),
        ],
        columns=["entry_time", "exit_time", "departed_at", "status", "rfid_uid"],
    )
    assert build_daily_report(frame) == [
        {"date": "2026-11-20", "entries": 4, "exits": 0},
        {"date": "2026-11-21", "entries": 0, "exits": 2},
    ]


def test_events_keep_rejected_and_retried_checks_after_ticket_snapshot_changes(
    tmp_path, monkeypatch
):
    import json

    from scripts import operational_report as report

    path = tmp_path / "events.db"
    init_db(path)
    monkeypatch.setattr(report, "DB_PATH", path)
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute("""INSERT INTO parking_logs(ticket_id,entry_time,exit_time,status,match_result,exit_manual_override)
            VALUES('T1','2026-11-20 23:50','2026-11-22 01:00','EXIT_APPROVED','MATCH',1)""")
        for kind, stamp, details in [
            (
                "VEHICLE_ENTRY",
                "2026-11-20 16:50",
                {"review_reason": "LOW_OCR_CONFIDENCE", "manual_override": False},
            ),
            (
                "VEHICLE_EXIT",
                "2026-11-20 17:05",
                {
                    "match_result": "MISMATCH",
                    "manual_override": True,
                    "review_reason": "PLATE_MISMATCH",
                },
            ),
            ("EXIT_REOPENED", "2026-11-21 03:02", {}),
            (
                "VEHICLE_EXIT",
                "2026-11-21 18:00",
                {"match_result": "MATCH", "manual_override": True, "review_reason": None},
            ),
        ]:
            conn.execute(
                "INSERT INTO parking_events(ticket_id,event_type,created_at,details_json) VALUES('T1',?,?,?)",
                (kind, stamp, json.dumps(details)),
            )
    rows = report.read_daily_report()
    assert [
        (r["date"], r["entries"], r["exits"], r["mismatches"], r["reviews"], r["manual_overrides"])
        for r in rows
    ] == [
        ("2026-11-20", 1, 0, 0, 1, 0),
        ("2026-11-21", 0, 0, 1, 1, 1),
        ("2026-11-22", 0, 0, 0, 0, 1),
    ]


def test_write_report_csv(tmp_path):
    rows = [{"date": "2026-04-25", "entries": 2, "exits": 1}]
    out = write_report_csv(rows, tmp_path / "report.csv")
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "date,entries,exits" in text
    assert "2026-04-25,2,1" in text


def test_report_cli_reads_existing_db_and_releases_it(tmp_path):
    db_path = tmp_path / "report.db"
    init_db(db_path)
    with closing(sqlite3.connect(db_path)) as conn, conn:
        conn.execute(
            """INSERT INTO parking_logs(ticket_id,entry_time,exit_time,departed_at,status,rfid_uid)
            VALUES ('T1','2026-11-20 22:50','2026-11-20 23:58','2026-11-21 00:04','COMPLETED','A1')"""
        )
    report_path = tmp_path / "report.csv"
    script = Path(__file__).resolve().parents[1] / "scripts" / "operational_report.py"
    subprocess.run(
        [sys.executable, str(script), "--out", str(report_path)],
        cwd=tmp_path,
        env={
            **os.environ,
            "ITS_BASE_DIR": str(tmp_path),
            "ITS_DB_NAME": db_path.name,
            "ITS_LOAD_ENV": "false",
        },
        timeout=30,
        check=True,
    )
    with report_path.open(encoding="utf-8") as report:
        assert [(r["date"], r["entries"], r["exits"]) for r in csv.DictReader(report)] == [
            ("2026-11-20", "1", "0"),
            ("2026-11-21", "0", "1"),
        ]
    assert len(fetch_logs(db_path)) == 1
    db_path.unlink()
