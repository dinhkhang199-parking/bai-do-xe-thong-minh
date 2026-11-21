"""Append-only evidence for cash and departure corrections in the offline demo."""

import json

from backend import billing, demo_operations, demo_shifts
from backend.db import append_parking_event
from backend.plate_format import normalize_generic_plate_text


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS demo_corrections (
        id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, ticket_id TEXT NOT NULL,
        kind TEXT NOT NULL, source_key TEXT NOT NULL, original_status TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'PENDING', amount INTEGER NOT NULL DEFAULT 0,
        reason TEXT NOT NULL, opened_by TEXT NOT NULL, opened_at TEXT NOT NULL,
        decision TEXT, decided_by TEXT, decided_at TEXT, applied_by TEXT, applied_at TEXT,
        source_shift INTEGER, applied_shift INTEGER, archived_receipt TEXT, original_departure TEXT)""")
    conn.execute("""CREATE UNIQUE INDEX IF NOT EXISTS demo_one_pending_correction
        ON demo_corrections(ticket_id) WHERE status IN ('PENDING','AUTHORIZED')""")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS demo_correction_ticket ON demo_corrections(ticket_id,id)"
    )

    if "payout_note" not in {row[1] for row in conn.execute("PRAGMA table_info(demo_corrections)")}:
        conn.execute("ALTER TABLE demo_corrections ADD COLUMN payout_note TEXT")


def _require_writer(actor):
    demo_operations.require_demo()
    if actor.role not in {"operator", "admin"}:
        raise billing.BillingError("Tài khoản không có quyền xử lý.", 403)


def revision(conn, ticket_id):
    return conn.execute(
        "SELECT coalesce(max(id),0) FROM demo_corrections WHERE ticket_id=? AND status='DONE'",
        (ticket_id,),
    ).fetchone()[0]


def assert_no_pending(conn, ticket_id):
    if conn.execute(
        """SELECT 1 FROM demo_corrections WHERE ticket_id=? AND status IN ('PENDING','AUTHORIZED')""",
        (ticket_id,),
    ).fetchone():
        raise billing.BillingError("Vé đang chờ xử lý đính chính. Mở vé để xem hồ sơ.")


def _public(row):
    data = {k: v for k, v in dict(row).items() if k not in {"archived_receipt", "request_id"}}
    if row["archived_receipt"]:
        original = json.loads(row["archived_receipt"])
        data["receipt"] = {
            k: original[k]
            for k in (
                "receipt_id",
                "amount",
                "method",
                "received_amount",
                "change_amount",
                "paid_by",
                "paid_at",
            )
        }
    return data


def ticket_context(conn, ticket_id):
    cases = conn.execute(
        "SELECT * FROM demo_corrections WHERE ticket_id=? ORDER BY id DESC", (ticket_id,)
    )
    event = conn.execute(
        """SELECT max(id) FROM parking_events WHERE ticket_id=? AND event_type='VEHICLE_DEPARTED'""",
        (ticket_id,),
    ).fetchone()[0]
    items = [_public(r) for r in cases]
    drawer = None
    if any(c["status"] == "AUTHORIZED" for c in items):
        active = conn.execute(
            "SELECT id,cashier FROM demo_shifts WHERE closed_at IS NULL"
        ).fetchone()
        drawer = dict(active) if active else None
    return {
        "revision": revision(conn, ticket_id),
        "departure_event": event,
        "cases": items,
        "drawer": drawer,
    }


def pending():
    demo_operations.require_demo()
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(demo_operations.DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        return [
            _public(r)
            for r in conn.execute("""SELECT c.*,p.plate_entry FROM demo_corrections c
            JOIN parking_logs p USING(ticket_id) WHERE c.status IN ('PENDING','AUTHORIZED') ORDER BY c.id""")
        ]


def _log(conn, ticket_id, action, case_id, actor):
    append_parking_event(
        ticket_id,
        action,
        actor_username=actor.username,
        actor_role=actor.role,
        details={"case_id": case_id},
        connection=conn,
    )


def request_case(ticket_id, kind, key, request_id, note, actor):
    _require_writer(actor)
    if kind not in {"void_cash", "refund_cash", "departure"} or not note.strip():
        raise billing.BillingError("Chọn loại đính chính và ghi lý do.", 400)
    with billing.transaction(demo_operations.DB_PATH) as conn:
        previous = conn.execute(
            "SELECT * FROM demo_corrections WHERE request_id=?", (request_id,)
        ).fetchone()
        if previous:
            if (ticket_id, kind, key, note.strip(), actor.username) != tuple(
                previous[k] for k in ("ticket_id", "kind", "source_key", "reason", "opened_by")
            ):
                raise billing.BillingError("Mã yêu cầu đã dùng cho hồ sơ khác.")
            return previous["id"]
        ticket = billing._ticket(conn, ticket_id)
        assert_no_pending(conn, ticket_id)
        demo_operations.check_case_hold(conn, ticket_id)
        amount = 0
        if kind == "departure":
            event = ticket_context(conn, ticket_id)["departure_event"]
            if (
                not event
                or not ticket["departed_at"]
                or ticket["status"] != "COMPLETED"
                or key != str(event)
            ):
                raise billing.BillingError("Cần đúng lần xác nhận xe qua. Tải lại vé.")
            event_kind = "departure"
        else:
            receipt = conn.execute(
                "SELECT * FROM parking_payments WHERE ticket_id=? AND receipt_id=?",
                (ticket_id, key),
            ).fetchone()
            if (
                not receipt
                or receipt["method"] != "cash"
                or receipt["amount"] <= 0
                or ticket["status"] not in {"EXIT_APPROVED", "COMPLETED"}
            ):
                raise billing.BillingError("Cần đúng phiếu tiền mặt còn hiệu lực.")
            if kind == "void_cash" and ticket["status"] != "EXIT_APPROVED":
                raise billing.BillingError("Xe đã qua. Chỉ hủy ghi thu nhầm khi vé còn chờ ra.")
            amount = receipt["amount"]
            event_kind = "payment"
        if conn.execute(
            "SELECT 1 FROM demo_corrections WHERE ticket_id=? AND source_key=? AND status='DONE'",
            (ticket_id, key),
        ).fetchone():
            raise billing.BillingError("Chứng từ đã được điều chỉnh.")
        shift = conn.execute(
            "SELECT shift_id FROM demo_shift_events WHERE ticket_id=? AND kind=?",
            (ticket_id, event_kind),
        ).fetchone()
        case_id = conn.execute(
            """INSERT INTO demo_corrections
            (request_id,ticket_id,kind,source_key,original_status,reason,opened_by,opened_at,amount,source_shift,original_departure)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                request_id,
                ticket_id,
                kind,
                key,
                ticket["status"],
                note.strip(),
                actor.username,
                billing.now().isoformat(),
                amount,
                shift[0] if shift else None,
                ticket["departed_at"],
            ),
        ).lastrowid
        _log(conn, ticket_id, "CORRECTION_REQUESTED", case_id, actor)
        return case_id


def _restore_departure(conn, case):
    tid = case["ticket_id"]
    row = conn.execute(
        "SELECT rowid AS seq,* FROM parking_logs WHERE ticket_id=?", (tid,)
    ).fetchone()
    if row["status"] != "COMPLETED" or row["departed_at"] != case["original_departure"]:
        raise billing.BillingError("Lượt xe đã thay đổi.")
    demo_operations.check_case_hold(conn, tid)
    uid = row["rfid_uid"]
    demo_operations.check_new_card(conn, uid)
    plate = normalize_generic_plate_text(row["plate_entry"])
    # New visits have a durable entry event. For imported visits without one, keep the
    # conservative ordering check so an ambiguous historical assignment needs review.
    others = conn.execute(
        f"""SELECT p.plate_entry,p.rfid_uid FROM parking_logs p WHERE p.ticket_id!=?
        AND (p.status IN {demo_operations.ACTIVE} OR EXISTS (
            SELECT 1 FROM parking_events e WHERE e.ticket_id=p.ticket_id AND e.event_type='VEHICLE_ENTRY' AND e.id>?
        ) OR (p.rowid>? AND NOT EXISTS (
            SELECT 1 FROM parking_events e WHERE e.ticket_id=p.ticket_id AND e.event_type='VEHICLE_ENTRY'
        )))""",
        (tid, int(case["source_key"]), row["seq"]),
    )
    for other in others:
        if uid and other["rfid_uid"] == uid:
            raise billing.BillingError("Thẻ RFID đã cấp cho lượt khác. Giữ hồ sơ để xác minh.")
        if normalize_generic_plate_text(other["plate_entry"]) == plate:
            raise billing.BillingError("Biển số đã gắn với lượt khác. Giữ hồ sơ để xác minh.")
    assignment = conn.execute(
        "SELECT zone FROM demo_assignments WHERE ticket_id=?", (tid,)
    ).fetchone()
    if not assignment or not any(
        s["zone"] == assignment[0] and s["available"] for s in demo_operations.inventory(conn)
    ):
        raise billing.BillingError("Chưa xác định được chỗ trống ở khu gốc.")
    if conn.execute(
        """SELECT 1 FROM demo_corrections WHERE ticket_id=? AND kind='refund_cash'
        AND original_status='COMPLETED' AND status='DONE'""",
        (tid,),
    ).fetchone():
        raise billing.BillingError(
            "Vé đã hoàn phí sau khi ra. Cần đối soát riêng trước khi mở lại."
        )
    conn.execute(
        "UPDATE parking_logs SET status='EXIT_APPROVED',departed_at=NULL WHERE ticket_id=?", (tid,)
    )
    conn.execute("DELETE FROM demo_shift_events WHERE ticket_id=? AND kind='departure'", (tid,))


def act(case_id, action, note, actor, expected_shift=None):
    _require_writer(actor)
    if action not in {"approve", "reject", "payout"} or not note.strip():
        raise billing.BillingError("Ghi căn cứ trước khi xác nhận.", 400)
    if action != "payout" and actor.role != "admin":
        raise billing.BillingError("Cần quản trị viên duyệt hồ sơ.", 403)
    with billing.transaction(demo_operations.DB_PATH) as conn:
        case = conn.execute("SELECT * FROM demo_corrections WHERE id=?", (case_id,)).fetchone()
        if not case:
            raise billing.BillingError("Không tìm thấy hồ sơ.", 404)
        if action == "payout":
            if (
                case["status"] == "DONE"
                and case["kind"] == "refund_cash"
                and case["applied_by"] == actor.username
                and case["applied_shift"] == expected_shift
                and case["payout_note"] == note.strip()
            ):
                return
            if case["status"] != "AUTHORIZED":
                raise billing.BillingError("Phiếu hoàn chưa được duyệt hoặc đã đóng.")
        elif case["status"] != "PENDING":
            already = (
                case["status"] == "REJECTED"
                if action == "reject"
                else case["status"] in {"AUTHORIZED", "DONE"}
            )
            if (
                already
                and case["decided_by"] == actor.username
                and case["decision"] == note.strip()
            ):
                return
            raise billing.BillingError("Hồ sơ đã có quyết định. Tải lại.")
        tid = case["ticket_id"]
        at = billing.now().isoformat()
        if action != "payout":
            status = "REJECTED" if action == "reject" else "AUTHORIZED"
            conn.execute(
                "UPDATE demo_corrections SET status=?,decision=?,decided_by=?,decided_at=? WHERE id=?",
                (status, note.strip(), actor.username, at, case_id),
            )
            if action == "reject" or case["kind"] == "refund_cash":
                _log(conn, tid, "CORRECTION_" + status, case_id, actor)
                return
        shift_id = None
        archive = None
        if case["kind"] == "departure":
            _restore_departure(conn, case)
            active = conn.execute("SELECT id FROM demo_shifts WHERE closed_at IS NULL").fetchone()
            shift_id = active[0] if active else None
        else:
            receipt = conn.execute(
                "SELECT * FROM parking_payments WHERE ticket_id=? AND receipt_id=?",
                (tid, case["source_key"]),
            ).fetchone()
            if not receipt:
                raise billing.BillingError("Phiếu gốc đã thay đổi.")
            shift = conn.execute("SELECT * FROM demo_shifts WHERE closed_at IS NULL").fetchone()
            if action == "payout":
                if not shift or shift["cashier"] != actor.username or expected_shift != shift["id"]:
                    raise billing.BillingError(
                        "Cần đúng người và ca đang giữ quỹ để xác nhận trả tiền."
                    )
                if demo_shifts._summary(conn, shift)["expected_cash"] < case["amount"]:
                    raise billing.BillingError("Quỹ hiện tại chưa đủ tiền hoàn.")
            shift_id = shift["id"] if shift else None
            if case["original_status"] == "EXIT_APPROVED":
                archive = json.dumps(dict(receipt), ensure_ascii=False)
                conn.execute(
                    "DELETE FROM parking_payments WHERE receipt_id=?", (case["source_key"],)
                )
                conn.execute(
                    "DELETE FROM demo_shift_events WHERE ticket_id=? AND kind='payment'", (tid,)
                )
        conn.execute(
            """UPDATE demo_corrections SET status='DONE',applied_by=?,applied_at=?,
            applied_shift=?,archived_receipt=?,payout_note=? WHERE id=?""",
            (
                actor.username,
                at,
                shift_id,
                archive,
                note.strip() if action == "payout" else None,
                case_id,
            ),
        )
        _log(conn, tid, "CORRECTION_APPLIED", case_id, actor)
