import json
import math
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime
from typing import Any
from uuid import uuid4

from backend import demo_operations
from backend.billing import (
    LOCAL_TZ,
    VEHICLE_TYPES,
    BillingError,
    calculate_fee,
    init_billing_schema,
    register_ticket,
)
from backend.config import DB_PATH
from backend.db import (
    AUDIT_LOGS_SCHEMA,
    PARKING_EVENTS_SCHEMA,
    append_audit_log,
    append_parking_event,
)
from backend.plate_format import format_confirmed_plate, normalize_generic_plate_text
from backend.validators import ValidationError, normalize_rfid_uid

ACTIVE_STATUS = "IN_PARKING"
COMPLETED_STATUS = "COMPLETED"
NEEDS_REVIEW_STATUS = "NEEDS_REVIEW"
EXIT_APPROVED_STATUS = "EXIT_APPROVED"
CANCELLED_STATUS = "CANCELLED"
PENDING_MATCH = "PENDING"
MATCH = "MATCH"
MISMATCH = "MISMATCH"
REVIEW_RESOLVED_MATCH = "RESOLVED_MATCH"
REVIEW_RESOLVED_APPROVED = "RESOLVED_APPROVED"
REVIEW_RESOLVED_REJECTED = "RESOLVED_REJECTED"
BLOCKING_ACTIVE_STATUSES = {ACTIVE_STATUS, NEEDS_REVIEW_STATUS, EXIT_APPROVED_STATUS}
FINAL_STATUSES = {COMPLETED_STATUS, CANCELLED_STATUS}
LOW_CONFIDENCE_THRESHOLD = 0.55


def create_ticket_id() -> str:
    return f"T{datetime.now(LOCAL_TZ).strftime('%Y%m%d%H%M%S')}{uuid4().hex[:16].upper()}"


def _utc_like_timestamp() -> str:
    # Keep the legacy helper name, but never store an ambiguous host-local time.
    return datetime.now(LOCAL_TZ).isoformat(timespec="seconds")


def _sanitize_plate_text(plate_text: str | None) -> str:
    return format_confirmed_plate(plate_text or "")


def _normalized_plate_text(plate_text: str | None) -> str:
    # OCR substitutions are candidate repair, never vehicle identity equality.
    return normalize_generic_plate_text(plate_text or "")


def _safe_confidence(value: float | None) -> float | None:
    if value is None:
        return None
    try:
        numeric = float(value)
    except (TypeError, ValueError, OverflowError):
        return 0.0
    if not math.isfinite(numeric):
        return 0.0
    if numeric < 0:
        return 0.0
    if numeric > 1:
        return 1.0
    return numeric


def _connect() -> sqlite3.Connection:
    return sqlite3.connect(DB_PATH)


@contextmanager
def _write_transaction():
    """Serialized read-check-write transaction.

    BEGIN IMMEDIATE acquires the write lock up front so that concurrent
    ticket operations cannot both pass a duplicate-status check.
    """
    conn = sqlite3.connect(DB_PATH, isolation_level=None)
    try:
        conn.execute("BEGIN IMMEDIATE")
        yield conn
        conn.execute("COMMIT")
    except Exception:
        try:
            conn.execute("ROLLBACK")
        except Exception:
            pass
        raise
    finally:
        conn.close()


def _actor_name(actor: Any | None) -> str | None:
    if actor is None:
        return None
    if isinstance(actor, str):
        return actor.strip() or None
    return getattr(actor, "username", None)


def _actor_role(actor: Any | None) -> str | None:
    if actor is None or isinstance(actor, str):
        return None
    return getattr(actor, "role", None)


def _json_details(**details) -> str:
    return json.dumps({k: v for k, v in details.items() if v is not None}, ensure_ascii=False)


def _review_reason(
    confidence: float | None,
    manual_override: bool,
    mismatch: bool = False,
    ocr_review_required: bool = False,
) -> str | None:
    reasons: list[str] = []
    if mismatch:
        reasons.append("PLATE_MISMATCH")
    if confidence is not None and confidence < LOW_CONFIDENCE_THRESHOLD and not manual_override:
        reasons.append("LOW_OCR_CONFIDENCE")
    if ocr_review_required and not manual_override:
        reasons.append("OCR_REVIEW_REQUIRED")
    return ";".join(reasons) or None


def vehicle_entry(
    plate_text: str,
    image_path: str | None = None,
    detected_path: str | None = None,
    plate_path: str | None = None,
    ocr_confidence: float | None = None,
    ocr_engine: str | None = None,
    ocr_text: str | None = None,
    manual_override: bool = False,
    ocr_review_required: bool = False,
    actor: Any | None = None,
    vehicle_type: str = "motorcycle",
    rfid_uid: str | None = None,
    lane_id: str | None = None,
) -> dict[str, Any]:
    uid = normalize_rfid_uid(rfid_uid) if rfid_uid is not None else None
    if vehicle_type not in VEHICLE_TYPES:
        raise BillingError("Loại xe không hợp lệ.", 400)
    clean_plate = _sanitize_plate_text(plate_text)
    normalized_plate = _normalized_plate_text(clean_plate)
    if not normalized_plate:
        return {"success": False, "message": "Invalid plate text", "plate_entry": clean_plate}

    confidence = _safe_confidence(ocr_confidence)
    review_reason = _review_reason(
        confidence, manual_override, ocr_review_required=ocr_review_required
    )
    review_required = bool(review_reason)

    with _write_transaction() as conn:
        if not conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='ticket_billing'"
        ).fetchone():
            # Compatibility for a legacy DB opened directly by the domain service.
            conn.execute(AUDIT_LOGS_SCHEMA)
            conn.execute(PARKING_EVENTS_SCHEMA)
            init_billing_schema(conn)
        cursor = conn.cursor()
        placeholders = ", ".join(["?"] * len(BLOCKING_ACTIVE_STATUSES))
        cursor.execute(
            f"SELECT ticket_id, plate_entry, entry_time, status FROM parking_logs WHERE status IN ({placeholders}) ORDER BY entry_time DESC",
            tuple(BLOCKING_ACTIVE_STATUSES),
        )
        existing = None
        for active_ticket_id, active_plate_entry, active_entry_time, status in cursor.fetchall():
            if _normalized_plate_text(active_plate_entry) == normalized_plate:
                existing = (active_ticket_id, active_entry_time, status)
                break
        if existing is not None:
            return {
                "success": False,
                "message": "Vehicle already has an active ticket",
                "ticket_id": existing[0],
                "plate_entry": clean_plate,
                "entry_time": existing[1],
                "status": existing[2],
            }

        ticket_id = create_ticket_id()
        entry_time = _utc_like_timestamp()
        existing_columns = {
            row[1] for row in cursor.execute("PRAGMA table_info(parking_logs)").fetchall()
        }
        required_columns = {
            "review_required": "INTEGER NOT NULL DEFAULT 0",
            "review_reason": "TEXT",
            "resolved_by": "TEXT",
            "resolved_at": "TEXT",
            "resolution_note": "TEXT",
            "cancel_reason": "TEXT",
            "entry_actor": "TEXT",
            "exit_actor": "TEXT",
            "rfid_uid": "TEXT",
            "fee_cutoff_at": "TEXT",
            "departed_at": "TEXT",
        }
        for column_name, column_type in required_columns.items():
            if column_name not in existing_columns:
                cursor.execute(f"ALTER TABLE parking_logs ADD COLUMN {column_name} {column_type}")
        existing_columns = {
            row[1] for row in cursor.execute("PRAGMA table_info(parking_logs)").fetchall()
        }
        insert_columns = [
            "ticket_id",
            "rfid_uid",
            "plate_entry",
            "plate_exit",
            "entry_time",
            "exit_time",
            "status",
            "match_result",
            "entry_image_path",
            "entry_detected_path",
            "entry_plate_path",
            "exit_image_path",
            "exit_detected_path",
            "exit_plate_path",
            "entry_ocr_confidence",
            "exit_ocr_confidence",
            "entry_ocr_engine",
            "exit_ocr_engine",
            "entry_ocr_text",
            "exit_ocr_text",
            "entry_manual_override",
            "exit_manual_override",
            "review_required",
            "review_reason",
            "entry_actor",
        ]
        insert_values = [
            ticket_id,
            uid,
            clean_plate,
            None,
            entry_time,
            None,
            ACTIVE_STATUS,
            PENDING_MATCH,
            image_path,
            detected_path,
            plate_path,
            None,
            None,
            None,
            confidence,
            None,
            ocr_engine,
            None,
            (ocr_text or "").strip() or None,
            None,
            1 if manual_override else 0,
            0,
            1 if review_required else 0,
            review_reason,
            _actor_name(actor),
        ]
        if "plate_number" in existing_columns and "plate_number" not in insert_columns:
            insert_columns.insert(1, "plate_number")
            insert_values.insert(1, clean_plate)
        if "time_in" in existing_columns and "time_in" not in insert_columns:
            time_index = insert_columns.index("entry_time")
            insert_columns.insert(time_index + 1, "time_in")
            insert_values.insert(time_index + 1, entry_time)
        if (
            uid
            and cursor.execute(
                f"SELECT 1 FROM parking_logs WHERE rfid_uid=? AND status IN ({placeholders})",
                (uid, *BLOCKING_ACTIVE_STATUSES),
            ).fetchone()
        ):
            return {
                "success": False,
                "message": "Thẻ RFID đang được dùng cho một lượt chưa kết thúc.",
            }
        assignment = {}
        if demo_operations.enabled():
            demo_operations.check_new_card(conn, uid)
            assignment = demo_operations.assign_place(conn, ticket_id, lane_id)
        placeholders = ", ".join(["?"] * len(insert_columns))
        columns_sql = ", ".join(insert_columns)
        cursor.execute(
            f"INSERT INTO parking_logs ({columns_sql}) VALUES ({placeholders})",
            tuple(insert_values),
        )
        register_ticket(conn, ticket_id, vehicle_type, entry_time, require_tariff=uid is not None)

        append_parking_event(
            ticket_id,
            "VEHICLE_ENTRY",
            actor_username=_actor_name(actor),
            actor_role=_actor_role(actor),
            plate_text=clean_plate,
            confidence=confidence,
            source=ocr_engine or "manual",
            details={
                "manual_override": manual_override,
                "review_reason": review_reason,
                **assignment,
            },
            connection=conn,
        )
        append_audit_log(
            _actor_name(actor),
            _actor_role(actor),
            "vehicle.entry",
            target_type="ticket",
            target_id=ticket_id,
            details_json=_json_details(plate=clean_plate, review_reason=review_reason),
            connection=conn,
        )
    return {
        "success": True,
        "ticket_id": ticket_id,
        "plate_entry": clean_plate,
        "entry_time": entry_time,
        **assignment,
        "status": ACTIVE_STATUS,
        "review_required": review_required,
        "review_reason": review_reason,
    }


def vehicle_exit(
    ticket_id: str,
    plate_text: str,
    image_path: str | None = None,
    detected_path: str | None = None,
    plate_path: str | None = None,
    ocr_confidence: float | None = None,
    ocr_engine: str | None = None,
    ocr_text: str | None = None,
    manual_override: bool = False,
    ocr_review_required: bool = False,
    actor: Any | None = None,
    rfid_uid: str | None = None,
) -> dict[str, Any]:
    uid = normalize_rfid_uid(rfid_uid) if rfid_uid is not None else None
    clean_ticket_id = (ticket_id or "").strip()
    if not clean_ticket_id:
        return {"success": False, "message": "Ticket ID is required"}

    clean_plate = _sanitize_plate_text(plate_text)
    if not _normalized_plate_text(clean_plate):
        return {"success": False, "message": "Invalid plate text", "plate_exit": clean_plate}

    confidence = _safe_confidence(ocr_confidence)
    with _write_transaction() as conn:
        cursor = conn.cursor()
        cursor.execute(
            """SELECT p.plate_entry, p.status, p.review_required, p.rfid_uid, p.entry_time, b.policy_json
            FROM parking_logs p LEFT JOIN ticket_billing b ON b.ticket_id=p.ticket_id
            WHERE p.ticket_id=?""",
            (clean_ticket_id,),
        )
        row = cursor.fetchone()
        if row is None:
            return {"success": False, "message": "Ticket ID not found"}

        plate_entry, status, entry_review_required, stored_uid, entry_time, policy = row
        if status in {COMPLETED_STATUS, EXIT_APPROVED_STATUS}:
            return {"success": False, "message": "Vehicle already checked out"}
        if status == CANCELLED_STATUS:
            return {"success": False, "message": "Ticket is cancelled"}
        if status == NEEDS_REVIEW_STATUS:
            return {
                "success": False,
                "message": "Ticket requires review before checkout can continue",
            }

        if demo_operations.enabled():
            demo_operations.check_case_hold(conn, clean_ticket_id)
        if stored_uid != uid:
            return {
                "success": False,
                "message": "Thẻ RFID chưa khớp vé đã chọn. Quét lại đúng thẻ.",
            }
        exit_time = _utc_like_timestamp()
        is_match = _normalized_plate_text(plate_entry) == _normalized_plate_text(clean_plate)
        match_result = MATCH if is_match else MISMATCH
        review_reason = _review_reason(
            confidence,
            manual_override,
            mismatch=not is_match,
            ocr_review_required=(ocr_review_required or bool(entry_review_required)),
        )
        review_required = bool(review_reason)
        new_status = NEEDS_REVIEW_STATUS if review_required else EXIT_APPROVED_STATUS
        fee_amount = None
        if policy and not review_required:
            fee_amount = calculate_fee(entry_time, exit_time, json.loads(policy))["amount"]
        cursor.execute(
            """
            UPDATE parking_logs
            SET plate_exit = ?, exit_time = ?, fee_cutoff_at = ?, status = ?, match_result = ?,
                exit_image_path = ?, exit_detected_path = ?, exit_plate_path = ?, exit_ocr_confidence = ?, exit_ocr_engine = ?,
                exit_ocr_text = ?, exit_manual_override = ?, review_required = ?, review_reason = ?, exit_actor = ?
            WHERE ticket_id = ? AND status = ?
            """,
            (
                clean_plate,
                exit_time,
                None if review_required else exit_time,
                new_status,
                match_result,
                image_path,
                detected_path,
                plate_path,
                confidence,
                ocr_engine,
                (ocr_text or "").strip() or None,
                1 if manual_override else 0,
                1 if review_required else 0,
                review_reason,
                _actor_name(actor),
                clean_ticket_id,
                ACTIVE_STATUS,
            ),
        )
        if cursor.rowcount == 0:
            return {"success": False, "message": "Vehicle already checked out"}

        append_parking_event(
            clean_ticket_id,
            "VEHICLE_EXIT",
            actor_username=_actor_name(actor),
            actor_role=_actor_role(actor),
            plate_text=clean_plate,
            confidence=confidence,
            source=ocr_engine or "manual",
            details={
                "manual_override": manual_override,
                "match_result": match_result,
                "review_reason": review_reason,
            },
            connection=conn,
        )
        append_audit_log(
            _actor_name(actor),
            _actor_role(actor),
            "vehicle.exit",
            target_type="ticket",
            target_id=clean_ticket_id,
            details_json=_json_details(
                plate_entry=plate_entry,
                plate_exit=clean_plate,
                match_result=match_result,
                status=new_status,
            ),
            connection=conn,
        )
    return {
        "success": True,
        "ticket_id": clean_ticket_id,
        "plate_entry": plate_entry,
        "plate_exit": clean_plate,
        "exit_time": exit_time,
        "fee_amount": fee_amount,
        "match_result": match_result,
        "status": new_status,
        "review_required": review_required,
        "review_reason": review_reason,
    }


def _reopen_rejected_exit(ticket_id: str, actor: Any, note: str) -> dict:
    if not note:
        raise ValidationError("Ghi lý do cần đối chiếu lại tại làn.")
    with _write_transaction() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM parking_logs WHERE ticket_id=?", (ticket_id,)).fetchone()
        if row is None:
            return {"success": False, "message": "Ticket ID not found"}
        if row["status"] != NEEDS_REVIEW_STATUS or row["match_result"] != REVIEW_RESOLVED_REJECTED:
            return {
                "success": False,
                "message": "Chỉ đối chiếu lại sau khi đã từ chối lần ra trước.",
            }
        snapshot = {key: row[key] for key in row.keys() if key.startswith("exit_")}
        for key in (
            "plate_exit",
            "match_result",
            "review_reason",
            "resolved_by",
            "resolved_at",
            "resolution_note",
        ):
            snapshot[key] = row[key]
        attempt_id = conn.execute(
            "INSERT INTO rejected_exit_attempts(ticket_id,snapshot_json) VALUES (?,?)",
            (ticket_id, json.dumps(snapshot, ensure_ascii=False)),
        ).lastrowid
        entry = conn.execute(
            "SELECT details_json FROM parking_events WHERE ticket_id=? AND event_type='VEHICLE_ENTRY' "
            "ORDER BY id LIMIT 1",
            (ticket_id,),
        ).fetchone()
        entry_reason = (
            json.loads(entry[0]).get("review_reason")
            if entry and entry[0]
            else "ENTRY_REVIEW_UNKNOWN"
        )
        conn.execute(
            """UPDATE parking_logs SET status=?,match_result=?,plate_exit=NULL,exit_time=NULL,
            fee_cutoff_at=NULL,exit_image_path=NULL,exit_detected_path=NULL,exit_plate_path=NULL,
            exit_ocr_confidence=NULL,exit_ocr_engine=NULL,exit_ocr_text=NULL,exit_manual_override=0,
            exit_actor=NULL,resolved_by=NULL,resolved_at=NULL,resolution_note=NULL,
            review_required=?,review_reason=? WHERE ticket_id=?""",
            (ACTIVE_STATUS, PENDING_MATCH, int(bool(entry_reason)), entry_reason, ticket_id),
        )
        details = {"attempt_id": attempt_id, "note": note}
        append_parking_event(
            ticket_id,
            "EXIT_REOPENED",
            actor_username=_actor_name(actor),
            actor_role=_actor_role(actor),
            details=details,
            connection=conn,
        )
        append_audit_log(
            _actor_name(actor),
            _actor_role(actor),
            "ticket.reopen_exit",
            target_type="ticket",
            target_id=ticket_id,
            details_json=_json_details(**details),
            connection=conn,
        )
    return {
        "success": True,
        "ticket_id": ticket_id,
        "status": ACTIVE_STATUS,
        "attempt_id": attempt_id,
    }


def resolve_review_ticket(
    ticket_id: str, resolution: str, actor: Any | None = None, note: str | None = None
) -> dict[str, Any]:
    clean_ticket_id = (ticket_id or "").strip()
    clean_resolution = (resolution or "").strip().upper()
    if clean_resolution == "RECHECK_EXIT":
        return _reopen_rejected_exit(clean_ticket_id, actor, (note or "").strip())
    if clean_resolution not in {"APPROVE_EXIT", "REJECT_EXIT", "MARK_MATCH"}:
        return {"success": False, "message": "Invalid resolution"}

    approved = clean_resolution != "REJECT_EXIT"
    note = (note or "").strip()
    if approved and not note:
        raise ValidationError("Nhập căn cứ đối chiếu trước khi duyệt xe ra.")
    match_result = (
        REVIEW_RESOLVED_MATCH
        if clean_resolution == "MARK_MATCH"
        else (
            REVIEW_RESOLVED_APPROVED
            if clean_resolution == "APPROVE_EXIT"
            else REVIEW_RESOLVED_REJECTED
        )
    )
    with _write_transaction() as conn:
        cursor = conn.cursor()
        row = cursor.execute(
            "SELECT status FROM parking_logs WHERE ticket_id = ?", (clean_ticket_id,)
        ).fetchone()
        if row is None:
            return {"success": False, "message": "Ticket ID not found"}
        if row[0] != NEEDS_REVIEW_STATUS:
            return {"success": False, "message": "Ticket does not require review"}
        resolved_at = _utc_like_timestamp()
        new_status = EXIT_APPROVED_STATUS if approved else NEEDS_REVIEW_STATUS
        cursor.execute(
            """
            UPDATE parking_logs
            SET status = ?, match_result = ?, review_required = ?, resolved_by = ?, resolved_at = ?, resolution_note = ?, fee_cutoff_at = ?
            WHERE ticket_id = ? AND status = ?
            """,
            (
                new_status,
                match_result,
                int(not approved),
                _actor_name(actor),
                resolved_at,
                note or None,
                resolved_at if approved else None,
                clean_ticket_id,
                NEEDS_REVIEW_STATUS,
            ),
        )
        append_parking_event(
            clean_ticket_id,
            "REVIEW_RESOLVED",
            actor_username=_actor_name(actor),
            actor_role=_actor_role(actor),
            details={"resolution": clean_resolution, "note": note},
            connection=conn,
        )
        append_audit_log(
            _actor_name(actor),
            _actor_role(actor),
            "ticket.resolve",
            target_type="ticket",
            target_id=clean_ticket_id,
            details_json=_json_details(resolution=clean_resolution, note=note),
            connection=conn,
        )
    return {
        "success": True,
        "ticket_id": clean_ticket_id,
        "status": new_status,
        "match_result": match_result,
        "resolved_at": resolved_at,
    }


def lookup_rfid_ticket(rfid_uid: str) -> dict | None:
    uid = normalize_rfid_uid(rfid_uid)
    with closing(_connect()) as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute(
            "SELECT ticket_id, plate_entry, status FROM parking_logs WHERE rfid_uid=? "
            "AND status IN ('IN_PARKING','NEEDS_REVIEW','EXIT_APPROVED')",
            (uid,),
        ).fetchone()
        return dict(row) if row else None


def confirm_departure(ticket_id: str, actor: Any, revision: int = 0) -> dict:
    with _write_transaction() as conn:
        row = conn.execute(
            """SELECT p.status, p.departed_at, p.rfid_uid IS NOT NULL OR b.policy_json IS NOT NULL,
                      pay.receipt_id
               FROM parking_logs p LEFT JOIN ticket_billing b ON b.ticket_id=p.ticket_id
               LEFT JOIN parking_payments pay ON pay.ticket_id=p.ticket_id WHERE p.ticket_id=?""",
            (ticket_id,),
        ).fetchone()
        if row is None:
            return {"success": False, "message": "Ticket ID not found"}
        status, prior_departure, receipt_required, receipt_id = row
        if demo_operations.enabled():
            from backend import demo_corrections

            demo_corrections.assert_no_pending(conn, ticket_id)
            if demo_corrections.revision(conn, ticket_id) != revision:
                raise BillingError("Vé đã đính chính. Mở lại vé và kiểm tra xe trước khi xác nhận.")
        if prior_departure:
            return {"success": True, "departed_at": prior_departure}
        if demo_operations.enabled():
            demo_operations.check_case_hold(conn, ticket_id)
        if status != EXIT_APPROVED_STATUS or (receipt_required and not receipt_id):
            return {
                "success": False,
                "message": "Cần duyệt đối chiếu và ghi phiếu thu cho vé có biểu phí trước khi xác nhận xe đã ra.",
            }
        departed_at = _utc_like_timestamp()
        if demo_operations.enabled():
            from backend import demo_shifts

            demo_shifts.record_event(conn, ticket_id, "departure", actor)
        conn.execute(
            "UPDATE parking_logs SET status=?, departed_at=? WHERE ticket_id=?",
            (COMPLETED_STATUS, departed_at, ticket_id),
        )
        append_parking_event(
            ticket_id,
            "VEHICLE_DEPARTED",
            actor_username=_actor_name(actor),
            actor_role=_actor_role(actor),
            connection=conn,
        )
        append_audit_log(
            _actor_name(actor),
            _actor_role(actor),
            "vehicle.departure",
            target_type="ticket",
            target_id=ticket_id,
            connection=conn,
        )
        return {"success": True, "departed_at": departed_at}


def cancel_ticket(
    ticket_id: str, actor: Any | None = None, reason: str | None = None
) -> dict[str, Any]:
    clean_ticket_id = (ticket_id or "").strip()
    clean_reason = (reason or "").strip()
    if not clean_reason:
        return {"success": False, "message": "Cancel reason is required"}
    with _write_transaction() as conn:
        cursor = conn.cursor()
        row = cursor.execute(
            "SELECT status FROM parking_logs WHERE ticket_id = ?", (clean_ticket_id,)
        ).fetchone()
        if row is None:
            return {"success": False, "message": "Ticket ID not found"}
        if demo_operations.enabled():
            demo_operations.check_case_hold(conn, clean_ticket_id)
        if row[0] in FINAL_STATUSES or row[0] == EXIT_APPROVED_STATUS:
            return {"success": False, "message": "Finalized ticket cannot be cancelled"}
        cursor.execute(
            "UPDATE parking_logs SET status = ?, cancel_reason = ?, review_required = 0 WHERE ticket_id = ?",
            (CANCELLED_STATUS, clean_reason, clean_ticket_id),
        )
        append_parking_event(
            clean_ticket_id,
            "TICKET_CANCELLED",
            actor_username=_actor_name(actor),
            actor_role=_actor_role(actor),
            details={"reason": clean_reason},
            connection=conn,
        )
        append_audit_log(
            _actor_name(actor),
            _actor_role(actor),
            "ticket.cancel",
            target_type="ticket",
            target_id=clean_ticket_id,
            details_json=_json_details(reason=clean_reason),
            connection=conn,
        )
    return {"success": True, "ticket_id": clean_ticket_id, "status": CANCELLED_STATUS}


def get_ticket_detail(ticket_id: str) -> dict | None:
    from backend.db import fetch_ticket_detail

    return fetch_ticket_detail(ticket_id, db_path=DB_PATH)
