"""Synthetic lane inventory and lost-card casework for the isolated academic demo."""

import os
import sqlite3
from contextlib import closing

from backend.billing import BillingError
from backend.config import DB_PATH
from backend.db import append_parking_event
from backend.plate_format import normalize_generic_plate_text
from backend.validators import normalize_rfid_uid, validate_plate_text

# The lane ID fixes the zone server-side. These capacities are teaching fixtures.
DEFAULT_LANE = "V3"
LANES = {"V1": "A", "V2": "A", "V3": "B", "V4": "C"}
CAPACITY = {"A": 1, "B": 8, "C": 0}
ACTIVE = "('IN_PARKING','NEEDS_REVIEW','EXIT_APPROVED')"


def enabled():
    return os.getenv("ITS_DEMO_OFFLINE") == "true"


def require_demo():
    if not enabled():
        raise BillingError("Chức năng chỉ dùng trong demo ngoại tuyến.", 404)


def init_schema(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS demo_assignments (
        ticket_id TEXT PRIMARY KEY, lane TEXT NOT NULL, zone TEXT NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS demo_lost_cards (
        id INTEGER PRIMARY KEY, request_id TEXT NOT NULL UNIQUE, plate TEXT NOT NULL,
        lane TEXT NOT NULL, intake_note TEXT NOT NULL, opened_by TEXT NOT NULL,
        opened_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
        ticket_id TEXT, status TEXT NOT NULL DEFAULT 'OPEN',
        decision_note TEXT, decided_by TEXT, decided_at TEXT)""")
    conn.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS demo_open_case ON demo_lost_cards(plate) WHERE status='OPEN'"
    )
    conn.execute(
        "CREATE TABLE IF NOT EXISTS demo_retired_cards (uid TEXT PRIMARY KEY, case_id INTEGER NOT NULL UNIQUE)"
    )


def initialize_demo():
    from backend import demo_corrections, demo_shifts

    require_demo()
    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        init_schema(conn)
        demo_shifts.init_schema(conn)
        demo_corrections.init_schema(conn)


def inventory(conn):
    occupied = dict(
        conn.execute(f"""SELECT a.zone, count(*) FROM demo_assignments a
        JOIN parking_logs p USING(ticket_id) WHERE p.status IN {ACTIVE} GROUP BY a.zone""")
    )
    return [
        {
            "lane": lane,
            "zone": zone,
            "capacity": CAPACITY[zone],
            "available": max(0, CAPACITY[zone] - occupied.get(zone, 0)),
        }
        for lane, zone in LANES.items()
    ]


def check_new_card(conn, uid):
    if uid and conn.execute("SELECT 1 FROM demo_retired_cards WHERE uid=?", (uid,)).fetchone():
        raise BillingError("Thẻ đã bị khóa sau khi báo mất. Dùng thẻ khác.", 409)


def assign_place(conn, ticket_id, lane):
    lane = DEFAULT_LANE if lane is None else lane
    slot = next((item for item in inventory(conn) if item["lane"] == lane), None)
    if slot is None:
        raise BillingError("Làn vào không hợp lệ.", 400)
    if not slot["available"]:
        message = "tạm đóng" if not slot["capacity"] else "đã đầy"
        raise BillingError(f"Khu {slot['zone']} {message}. Chọn làn ở khu khác.", 409)
    conn.execute("INSERT INTO demo_assignments VALUES (?,?,?)", (ticket_id, lane, slot["zone"]))
    return {"lane": lane, "zone": slot["zone"]}


def check_case_hold(conn, ticket_id):
    if conn.execute(
        "SELECT 1 FROM demo_lost_cards WHERE ticket_id=? AND status='OPEN'", (ticket_id,)
    ).fetchone():
        raise BillingError("Vé đang có hồ sơ mất thẻ. Cần quản trị viên xử lý.", 409)


def lane_overview():
    require_demo()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.execute("BEGIN")
        unassigned = conn.execute(f"""SELECT count(*) FROM parking_logs p
            LEFT JOIN demo_assignments a USING(ticket_id)
            WHERE a.ticket_id IS NULL AND p.status IN {ACTIVE}""").fetchone()[0]
        return {"items": inventory(conn), "unassigned": unassigned}


def list_cases():
    require_demo()
    with closing(sqlite3.connect(DB_PATH)) as conn:
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM demo_lost_cards ORDER BY status='OPEN' DESC,id DESC")
        return [dict(row) for row in rows]


def open_case(request_id, plate, lane, note, ticket_id, actor):
    require_demo()
    plate = validate_plate_text(plate)
    if lane not in {"R1", "R2"} or not note.strip():
        raise BillingError("Chọn làn ra và ghi thông tin tiếp nhận.", 400)
    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        previous = conn.execute(
            "SELECT * FROM demo_lost_cards WHERE request_id=?", (request_id,)
        ).fetchone()
        if previous:
            if (
                previous["plate"] != plate
                or previous["lane"] != lane
                or previous["intake_note"] != note.strip()
                or (ticket_id and previous["ticket_id"] != ticket_id)
            ):
                raise BillingError("Mã yêu cầu đã gắn với hồ sơ khác.", 409)
            return dict(previous)
        candidates = conn.execute(
            f"SELECT ticket_id, plate_entry, rfid_uid FROM parking_logs WHERE status IN {ACTIVE}"
        )
        match = next(
            (
                r
                for r in candidates
                if normalize_generic_plate_text(r["plate_entry"])
                == normalize_generic_plate_text(plate)
            ),
            None,
        )
        if ticket_id and (not match or match["ticket_id"] != ticket_id):
            raise BillingError("Vé được chọn chưa khớp biển số hoặc đã đóng.", 409)
        if match and not match["rfid_uid"]:
            raise BillingError("Vé QR không dùng thẻ RFID.", 409)
        linked_id = match["ticket_id"] if match else None
        if linked_id:
            from backend import demo_corrections

            demo_corrections.assert_no_pending(conn, linked_id)
        if conn.execute(
            "SELECT 1 FROM demo_lost_cards WHERE plate=? AND status='OPEN'", (plate,)
        ).fetchone():
            raise BillingError("Đã có hồ sơ mở cho biển này. Xem mục Cần kiểm tra.", 409)
        case_id = conn.execute(
            """INSERT INTO demo_lost_cards(request_id,plate,lane,intake_note,opened_by,ticket_id)
            VALUES(?,?,?,?,?,?)""",
            (request_id, plate, lane, note.strip(), actor.username, linked_id),
        ).lastrowid
        append_parking_event(
            linked_id,
            "LOST_CARD_REPORTED",
            actor_username=actor.username,
            actor_role=actor.role,
            details={"case_id": case_id, "lane": lane},
            connection=conn,
        )
        return dict(conn.execute("SELECT * FROM demo_lost_cards WHERE id=?", (case_id,)).fetchone())


def decide_case(case_id, decision, note, ticket_id, replacement, actor):
    require_demo()
    if actor.role != "admin":
        raise BillingError("Chỉ quản trị viên demo được kết luận hồ sơ.", 403)
    if decision not in {"APPROVED", "REJECTED"} or not note.strip():
        raise BillingError("Chọn quyết định và ghi căn cứ xác minh.", 400)
    with closing(sqlite3.connect(DB_PATH)) as conn, conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN IMMEDIATE")
        case = conn.execute("SELECT * FROM demo_lost_cards WHERE id=?", (case_id,)).fetchone()
        if not case:
            raise BillingError("Không tìm thấy hồ sơ.", 404)
        if case["status"] != "OPEN":
            raise BillingError("Hồ sơ đã được kết luận. Kiểm tra quyết định đã lưu.", 409)
        linked_id = case["ticket_id"]
        if decision == "APPROVED":
            if linked_id and linked_id != ticket_id:
                raise BillingError("Mã vé xác minh phải khớp hồ sơ.", 409)
            ticket = conn.execute(
                f"""SELECT plate_entry,rfid_uid FROM parking_logs WHERE ticket_id=?
                AND status IN {ACTIVE}
                    AND (ticket_id=? OR unixepoch(
                            CASE WHEN substr(entry_time,-6,1) IN ('+','-') OR upper(substr(entry_time,-1))='Z'
                                 THEN entry_time ELSE entry_time || '+07:00' END
                        ) < unixepoch(?))""",
                (ticket_id, linked_id, case["opened_at"]),
            ).fetchone()
            if (
                not ticket
                or not ticket["rfid_uid"]
                or normalize_generic_plate_text(ticket["plate_entry"])
                != normalize_generic_plate_text(case["plate"])
            ):
                raise BillingError("Cần xác định đúng lượt RFID của xe tại thời điểm báo mất.", 409)
            from backend import demo_corrections

            demo_corrections.assert_no_pending(conn, ticket_id)
            uid = normalize_rfid_uid(replacement or "")
            check_new_card(conn, uid)
            if conn.execute(
                f"SELECT 1 FROM parking_logs WHERE rfid_uid=? AND status IN {ACTIVE}", (uid,)
            ).fetchone():
                raise BillingError("Thẻ thay thế đang dùng. Chọn thẻ rảnh khác.", 409)
            linked_id = ticket_id
            conn.execute(
                "INSERT INTO demo_retired_cards VALUES(?,?)", (ticket["rfid_uid"], case_id)
            )
            conn.execute("UPDATE parking_logs SET rfid_uid=? WHERE ticket_id=?", (uid, linked_id))
        conn.execute(
            """UPDATE demo_lost_cards SET status=?, decision_note=?, decided_by=?,
            decided_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),ticket_id=? WHERE id=?""",
            (decision, note.strip(), actor.username, linked_id, case_id),
        )
        append_parking_event(
            linked_id,
            "LOST_CARD_DECIDED",
            actor_username=actor.username,
            actor_role=actor.role,
            details={"case_id": case_id, "decision": decision},
            connection=conn,
        )
        return dict(conn.execute("SELECT * FROM demo_lost_cards WHERE id=?", (case_id,)).fetchone())
