"""Single cash drawer handovers in the offline demo."""

import json
import sqlite3
from contextlib import closing

from backend import billing, demo_operations


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS demo_shifts (
        id INTEGER PRIMARY KEY, cashier TEXT NOT NULL, opened_at TEXT NOT NULL,
        opening_cash INTEGER NOT NULL, closed_at TEXT, counted_cash INTEGER,
        difference_note TEXT, waiting_at_close TEXT)""")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS demo_one_open_shift
        ON demo_shifts ((1)) WHERE closed_at IS NULL""")
    conn.execute("""CREATE TABLE IF NOT EXISTS demo_shift_events (
        ticket_id TEXT NOT NULL, kind TEXT NOT NULL, shift_id INTEGER NOT NULL,
        PRIMARY KEY(ticket_id, kind))""")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS demo_shift_events_by_shift ON demo_shift_events(shift_id)"
    )
    conn.execute("""CREATE TABLE IF NOT EXISTS demo_drawer_disputes (
        id INTEGER PRIMARY KEY, shift_id INTEGER NOT NULL, request_id TEXT NOT NULL UNIQUE,
        reported_cash INTEGER NOT NULL, reported_by TEXT NOT NULL, reported_at TEXT NOT NULL,
        reason TEXT NOT NULL, final_cash INTEGER, resolved_by TEXT, resolved_at TEXT, decision TEXT)""")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS demo_drawer_pending ON demo_drawer_disputes(shift_id)
        WHERE resolved_at IS NULL""")

    # Preserve signed handovers independently of corrections posted in later shifts.
    for table, column in (("demo_shifts", "totals_at_close"), ("demo_drawer_disputes", "outcome")):
        if column not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} TEXT")
    conn.execute(
        "UPDATE demo_drawer_disputes SET outcome='approve' WHERE resolved_at IS NOT NULL AND outcome IS NULL"
    )


def record_event(conn, ticket_id, kind, actor):
    # Called inside the same write transaction as the original receipt or departure.
    shift = conn.execute(
        "SELECT id,cashier,closed_at FROM demo_shifts ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if shift is None:
        return  # The existing standalone demo works until the first drawer is opened.
    shift_id, cashier, closed_at = shift
    if closed_at or cashier != actor.username:
        raise billing.BillingError(
            "Hãy nhận ca tại mục Bàn giao ca trước khi thu tiền hoặc xác nhận xe qua."
        )
    conn.execute(
        "INSERT INTO demo_shift_events(ticket_id,kind,shift_id) VALUES (?,?,?)",
        (ticket_id, kind, shift_id),
    )


def _waiting(conn):
    return [
        dict(row)
        for row in conn.execute("""SELECT p.ticket_id,p.plate_entry,r.paid_at,r.amount,
        r.receipt_id,r.paid_by,e.shift_id AS paid_shift
        FROM parking_logs p JOIN parking_payments r USING(ticket_id)
        LEFT JOIN demo_shift_events e ON e.ticket_id=p.ticket_id AND e.kind='payment'
        WHERE p.status='EXIT_APPROVED' AND p.departed_at IS NULL ORDER BY r.paid_at,p.ticket_id""")
    ]


def _summary(conn, row):
    shift = dict(row)
    totals = conn.execute(
        """SELECT
        coalesce(sum(CASE WHEN r.method='cash' THEN r.amount END),0) AS cash,
        coalesce(sum(CASE WHEN r.method!='cash' THEN r.amount END),0) AS transfer,
        count(r.receipt_id) AS receipts, count(CASE WHEN e.kind='departure' THEN 1 END) AS departures
        FROM demo_shift_events e LEFT JOIN parking_payments r
        ON r.ticket_id=e.ticket_id AND e.kind='payment' WHERE e.shift_id=?""",
        (shift["id"],),
    ).fetchone()
    shift.update(dict(totals))
    movements = conn.execute(
        """SELECT
        coalesce(sum(CASE WHEN archived_receipt IS NOT NULL AND source_shift=:s THEN amount END),0) archived_cash,
        count(CASE WHEN archived_receipt IS NOT NULL AND source_shift=:s THEN 1 END) archived_count,
        coalesce(sum(CASE WHEN kind='refund_cash' AND applied_shift=:s THEN amount END),0) refunded,
        coalesce(sum(CASE WHEN kind='void_cash' AND source_shift=:s AND applied_shift=:s THEN amount END),0) voided,
        coalesce(sum(CASE WHEN kind='void_cash' AND source_shift=:s AND applied_shift IS NOT :s THEN amount END),0) voided_after_close,
        count(CASE WHEN kind='departure' AND source_shift=:s THEN 1 END) corrected_exits
        FROM demo_corrections WHERE status='DONE' AND (source_shift=:s OR applied_shift=:s)""",
        {"s": shift["id"]},
    ).fetchone()
    shift["cash"] += movements["archived_cash"]
    shift["receipts"] += movements["archived_count"]
    shift["refunded"] = movements["refunded"]
    shift["voided"] = movements["voided"]
    shift["voided_after_close"] = movements["voided_after_close"]
    shift["corrected_exits"] = movements["corrected_exits"]
    shift["totals_at_close"] = json.loads(shift.get("totals_at_close") or "null")
    shift["expected_cash"] = (
        shift["opening_cash"] + shift["cash"] - shift["refunded"] - shift["voided"]
    )
    shift["disputes"] = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM demo_drawer_disputes WHERE shift_id=? ORDER BY id DESC", (shift["id"],)
        )
    ]
    shift["waiting_at_close"] = json.loads(shift["waiting_at_close"] or "[]")
    return shift


def overview():
    demo_operations.require_demo()
    with closing(sqlite3.connect(demo_operations.DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        rows = conn.execute("""SELECT s.*, next.cashier AS received_by,next.opened_at AS received_at
            FROM demo_shifts s LEFT JOIN demo_shifts next ON next.id=s.id+1 ORDER BY s.id DESC LIMIT 10""")
        return {"shifts": [_summary(conn, row) for row in rows], "waiting": _waiting(conn)}


def open_shift(previous_id, opening_cash, actor):
    demo_operations.require_demo()
    with billing.transaction(demo_operations.DB_PATH) as conn:
        last = conn.execute("SELECT * FROM demo_shifts ORDER BY id DESC LIMIT 1").fetchone()
        if (last and (last["closed_at"] is None or last["id"] != previous_id)) or (
            not last and previous_id
        ):
            raise billing.BillingError("Ca đã thay đổi. Tải lại để kiểm tra người đang giữ quỹ.")
        dispute = _latest_dispute(conn, previous_id)
        if dispute and dispute["resolved_at"] is None:
            raise billing.BillingError("Đang chờ quản lý đối soát quỹ.")
        if last and opening_cash != _agreed_cash(conn, last):
            raise billing.BillingError(
                "Số tiền nhận phải khớp biên bản bàn giao hoặc số quản lý đã duyệt. Kiểm lại quỹ."
            )
        return conn.execute(
            "INSERT INTO demo_shifts(cashier,opened_at,opening_cash) VALUES(?,?,?)",
            (actor.username, billing.now().isoformat(), opening_cash),
        ).lastrowid


def _agreed_cash(conn, last):
    approved = conn.execute(
        "SELECT final_cash FROM demo_drawer_disputes WHERE shift_id=? AND outcome='approve' ORDER BY id DESC LIMIT 1",
        (last["id"],),
    ).fetchone()
    return approved[0] if approved else last["counted_cash"]


def _latest_dispute(conn, shift_id):
    return conn.execute(
        "SELECT * FROM demo_drawer_disputes WHERE shift_id=? ORDER BY id DESC LIMIT 1", (shift_id,)
    ).fetchone()


def dispute_cash(shift_id, request_id, counted_cash, note, actor):
    demo_operations.require_demo()
    with billing.transaction(demo_operations.DB_PATH) as conn:
        old = conn.execute(
            "SELECT * FROM demo_drawer_disputes WHERE request_id=?", (request_id,)
        ).fetchone()
        if old:
            if (old["shift_id"], old["reported_by"], old["reported_cash"], old["reason"]) != (
                shift_id,
                actor.username,
                counted_cash,
                note.strip(),
            ):
                raise billing.BillingError("Mã yêu cầu đã dùng.")
            return old["id"]
        last = conn.execute("SELECT * FROM demo_shifts ORDER BY id DESC LIMIT 1").fetchone()
        if not last or last["id"] != shift_id or not last["closed_at"]:
            raise billing.BillingError("Ca này chưa chốt hoặc đã có người nhận.")
        prior = _latest_dispute(conn, shift_id)
        if prior and prior["resolved_at"] is None:
            raise billing.BillingError("Đã có yêu cầu đang chờ đối soát.")
        expected = _agreed_cash(conn, last)
        if counted_cash == expected or not note.strip():
            raise billing.BillingError("Nhập số đếm khác số bàn giao và ghi lý do.")
        return conn.execute(
            """INSERT INTO demo_drawer_disputes
            (shift_id,request_id,reported_cash,reported_by,reported_at,reason) VALUES(?,?,?,?,?,?)""",
            (
                shift_id,
                request_id,
                counted_cash,
                actor.username,
                billing.now().isoformat(),
                note.strip(),
            ),
        ).lastrowid


def resolve_cash(dispute_id, counted_cash, note, actor, decision="approve"):
    demo_operations.require_demo()
    if actor.role != "admin" or not note.strip():
        raise billing.BillingError(
            "Quản trị viên cần ghi căn cứ kiểm quỹ.", 403 if actor.role != "admin" else 400
        )
    with billing.transaction(demo_operations.DB_PATH) as conn:
        if decision not in {"approve", "reject"} or (
            decision == "approve" and counted_cash is None
        ):
            raise billing.BillingError(
                "Chọn kết quả kiểm đếm và nhập số đã xác minh khi duyệt.", 400
            )
        if decision == "reject":
            counted_cash = None
        row = conn.execute(
            "SELECT * FROM demo_drawer_disputes WHERE id=?", (dispute_id,)
        ).fetchone()
        if not row:
            raise billing.BillingError("Không tìm thấy biên bản.", 404)
        if row["resolved_at"]:
            if (row["final_cash"], row["decision"], row["resolved_by"], row["outcome"]) != (
                counted_cash,
                note.strip(),
                actor.username,
                decision,
            ):
                raise billing.BillingError("Đã ghi kết quả kiểm quỹ.")
            return
        conn.execute(
            """UPDATE demo_drawer_disputes SET final_cash=?,decision=?,resolved_by=?,resolved_at=?,outcome=?
            WHERE id=?""",
            (
                counted_cash,
                note.strip(),
                actor.username,
                billing.now().isoformat(),
                decision,
                dispute_id,
            ),
        )


def close_shift(shift_id, counted_cash, note, actor):
    demo_operations.require_demo()
    with billing.transaction(demo_operations.DB_PATH) as conn:
        row = conn.execute("SELECT * FROM demo_shifts WHERE id=?", (shift_id,)).fetchone()
        if row is None or row["cashier"] != actor.username:
            raise billing.BillingError("Chỉ người giữ quỹ của ca này được chốt.", 403)
        if row["closed_at"]:
            if row["counted_cash"] == counted_cash and row["difference_note"] == note.strip():
                return
            raise billing.BillingError("Ca đã chốt. Kiểm tra biên bản đã lưu.")
        summary = _summary(conn, row)
        if counted_cash != summary["expected_cash"] and not note.strip():
            raise billing.BillingError("Tiền đếm lệch với quỹ dự kiến. Kiểm lại hoặc ghi lý do.")
        conn.execute(
            """UPDATE demo_shifts SET closed_at=?,counted_cash=?,difference_note=?,waiting_at_close=?,totals_at_close=?
                     WHERE id=?""",
            (
                billing.now().isoformat(),
                counted_cash,
                note.strip(),
                json.dumps(_waiting(conn), ensure_ascii=False),
                json.dumps(
                    {
                        k: summary[k]
                        for k in (
                            "cash",
                            "receipts",
                            "departures",
                            "expected_cash",
                            "voided",
                            "refunded",
                        )
                    }
                ),
                shift_id,
            ),
        )
