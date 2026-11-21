import base64
import io
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from PIL import Image

import api.main as api_main
from backend import billing, parking_service
from backend.auth import AuthUser
from backend.db import init_db, rejected_exit_snapshot
from backend.validators import ValidationError

ADMIN = AuthUser(username="fixture-admin", role="admin")
OPERATOR = AuthUser(username="fixture-operator", role="operator")
VIEWER = AuthUser(username="fixture-viewer", role="viewer")
BASE = "2026-11-01T08:00:00+07:00"


@pytest.fixture
def store(tmp_path, monkeypatch):
    path = tmp_path / "parking.db"
    init_db(path)
    monkeypatch.setattr(billing, "DB_PATH", path)
    monkeypatch.setattr(parking_service, "DB_PATH", path)
    return path


def enable(vehicle="motorcycle", **changes):
    current = next(item for item in billing.get_tariffs() if item["vehicle_type"] == vehicle)
    values = {key: current[key] for key in billing.SAMPLE_TARIFFS[vehicle]}
    return billing.set_tariff(
        vehicle, {**values, "revision": current["revision"], "enabled": True, **changes}, ADMIN
    )


def ticket(store, plate="59-B1 123.45", complete=True):
    result = parking_service.vehicle_entry(plate, manual_override=True, actor=OPERATOR)
    with sqlite3.connect(store) as conn:
        conn.execute(
            "UPDATE parking_logs SET entry_time=?,exit_time=?,status=? WHERE ticket_id=?",
            (
                BASE,
                "2026-11-01T11:00:00+07:00" if complete else None,
                "COMPLETED" if complete else "IN_PARKING",
                result["ticket_id"],
            ),
        )
    return result["ticket_id"]


def test_default_prices_are_samples_and_not_chargeable(store):
    assert all(not policy["enabled"] for policy in billing.get_tariffs())
    tid = ticket(store)
    assert billing.get_finance(tid)["amount"] is None
    enable()
    assert billing.get_finance(tid)["state"] == "unconfigured"


def test_v6_migration_preserves_existing_quote_and_receipt(store):
    enable()
    due = ticket(store)
    paid = ticket(store, plate="59-B1 123.46")
    original = billing.get_finance(due)
    quote = billing.get_finance(paid)
    receipt = billing.record_payment(
        paid, quote["amount"], quote["quote_id"], "cash", 5000, OPERATOR
    )["receipt"]
    with sqlite3.connect(store) as conn:
        conn.execute("DROP INDEX idx_open_rfid")
        for column in ("rfid_uid", "fee_cutoff_at", "departed_at"):
            conn.execute(f"ALTER TABLE parking_logs DROP COLUMN {column}")
        conn.execute("DELETE FROM schema_migrations WHERE version=7")
    init_db(store)
    init_db(store)
    assert billing.get_finance(due) == original
    assert billing.get_finance(paid)["receipt"] == receipt
    assert (
        billing.record_payment(
            due, original["amount"], original["quote_id"], "cash", 5000, OPERATOR
        )["receipt"]["billed_until"]
        == original["billed_until"]
    )


@pytest.mark.parametrize(
    "minutes,amount",
    [
        (0, 0),
        (10, 0),
        (11, 3000),
        (120, 3000),
        (121, 4000),
        (180, 4000),
        (1440, 20000),
        (1441, 23000),
        (2880, 40000),
    ],
)
def test_hourly_rounding_grace_and_rolling_daily_cap(minutes, amount):
    end = datetime.fromisoformat(BASE) + timedelta(minutes=minutes)
    assert (
        billing.calculate_fee(BASE, end.isoformat(), billing.SAMPLE_TARIFFS["motorcycle"])["amount"]
        == amount
    )


def test_seconds_and_timezones_are_normalized():
    policy = billing.SAMPLE_TARIFFS["motorcycle"]
    assert billing.calculate_fee(BASE, "2026-11-01T03:00:01Z", policy)["amount"] == 4000
    assert (
        billing.calculate_fee("2026-11-01 08:00:00", "2026-11-01T01:10:00Z", policy)["amount"] == 0
    )
    with pytest.raises(billing.BillingError):
        billing.calculate_fee(BASE, "2026-10-31T08:00:00+07:00", policy)


def test_flat_rate_is_per_visit_and_zero_cap_means_uncapped():
    flat = {**billing.SAMPLE_TARIFFS["motorcycle"], "mode": "flat"}
    assert billing.calculate_fee(BASE, "2026-11-05T08:00:00+07:00", flat)["amount"] == 5000
    uncapped = {**flat, "mode": "hourly", "daily_cap": 0}
    assert billing.calculate_fee(BASE, "2026-11-02T08:00:00+07:00", uncapped)["amount"] == 25000


def test_price_snapshot_and_revision_conflict(store):
    policy = enable()
    tid = ticket(store)
    enable(first_amount=9999)
    assert billing.get_finance(tid)["amount"] == 4000
    with pytest.raises(billing.BillingError, match="thay đổi"):
        billing.set_tariff("motorcycle", policy, ADMIN)
    with pytest.raises(billing.BillingError):
        billing.set_tariff("motorcycle", policy, OPERATOR)


@pytest.mark.parametrize("flat_amount", [0, 3000])
def test_qr_with_tariff_needs_receipt_and_departure(store, monkeypatch, flat_amount):
    enable(mode="flat", flat_amount=flat_amount, grace_minutes=0)
    monkeypatch.setattr(parking_service, "_utc_like_timestamp", lambda: BASE)
    tid = parking_service.vehicle_entry("59-B1 123.45")["ticket_id"]
    enable(mode="flat", flat_amount=9000)
    cutoff = "2026-11-01T08:05:00+07:00"
    monkeypatch.setattr(parking_service, "_utc_like_timestamp", lambda: cutoff)
    approval = parking_service.vehicle_exit(tid, "59-B1 123.45")
    assert (approval["status"], approval["fee_amount"]) == ("EXIT_APPROVED", flat_amount)
    assert not parking_service.confirm_departure(tid, OPERATOR)["success"]
    quote = billing.get_finance(tid)
    receipt = billing.record_payment(tid, flat_amount, quote["quote_id"], "cash", 10000, OPERATOR)
    assert receipt["receipt"]["change_amount"] == 10000 - flat_amount
    paid = billing.ticket_pass(tid)
    assert paid["ticket"]["status"] == "EXIT_APPROVED" and paid["ticket"]["departed_at"] is None
    departure = parking_service.confirm_departure(tid, OPERATOR)
    assert departure["success"] and parking_service.confirm_departure(tid, OPERATOR) == departure
    assert billing.ticket_pass(tid)["ticket"]["status"] == "COMPLETED"


def test_rfid_tariff_required_and_rollback(store):
    with pytest.raises(billing.BillingError):
        parking_service.vehicle_entry("59B112345", rfid_uid="000a")
    with sqlite3.connect(store) as conn:
        for table in ("parking_logs", "ticket_billing", "parking_events"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0
    assert parking_service.lookup_rfid_ticket("000a") is None


@pytest.mark.parametrize("bad_uid", ["", "  ", "12 G4", "1" * 65, "１２"])
def test_bad_rfid_input_rejected(store, bad_uid):
    with pytest.raises(ValidationError):
        parking_service.vehicle_entry("59B112345", rfid_uid=bad_uid)


def test_rfid_lookup_closes_its_connection(store, monkeypatch):
    connection = sqlite3.connect(store)
    monkeypatch.setattr(parking_service, "_connect", lambda: connection)
    try:
        assert parking_service.lookup_rfid_ticket("000A") is None
        with pytest.raises(sqlite3.ProgrammingError, match="closed"):
            connection.execute("SELECT 1")
    finally:
        connection.close()


def test_duplicate_rfid_concurrent_entries(store):
    from threading import Barrier

    enable()
    barrier = Barrier(4)

    def issue(number):
        barrier.wait()
        return parking_service.vehicle_entry(f"59B11234{number}", rfid_uid="000A")

    with ThreadPoolExecutor(4) as workers:
        results = list(workers.map(issue, range(4)))
    assert sum(r["success"] for r in results) == 1
    assert parking_service.lookup_rfid_ticket("A") is None
    assert parking_service.lookup_rfid_ticket("000a")["status"] == "IN_PARKING"


def test_rfid_review_cutoff_receipt_and_physical_departure(store, monkeypatch):
    enable()

    def at(hhmm):
        stamp = f"2026-11-19T{hhmm}:00+07:00"
        monkeypatch.setattr(parking_service, "_utc_like_timestamp", lambda: stamp)
        monkeypatch.setattr(billing, "now", lambda: datetime.fromisoformat(stamp))
        return stamp

    at("22:50")
    tid = parking_service.vehicle_entry("59B112345", rfid_uid="000a")["ticket_id"]
    at("22:59")
    for wrong in (None, "000B"):
        assert not parking_service.vehicle_exit(tid, "59B112346", rfid_uid=wrong)["success"]
    assert (
        parking_service.vehicle_exit(tid, "59B112346", rfid_uid="000A")["status"] == "NEEDS_REVIEW"
    )
    assert not parking_service.vehicle_entry("59B122222", rfid_uid="000A")["success"]
    for action in ("APPROVE_EXIT", "MARK_MATCH"):
        for note in (None, "  "):
            with pytest.raises(ValidationError):
                parking_service.resolve_review_ticket(tid, action, OPERATOR, note)
    assert (
        parking_service.resolve_review_ticket(tid, "REJECT_EXIT", OPERATOR)["status"]
        == "NEEDS_REVIEW"
    )
    assert not billing.get_finance(tid)["payable"]
    cutoff = at("23:02")
    assert (
        parking_service.resolve_review_ticket(tid, "MARK_MATCH", OPERATOR, "  Đã đối chiếu ảnh  ")[
            "status"
        ]
        == "EXIT_APPROVED"
    )
    quote = billing.get_finance(tid)
    assert (quote["amount"], quote["duration_minutes"], quote["billed_until"]) == (3000, 12, cutoff)
    assert billing.payment_overview()["items"][0]["amount"] == quote["amount"]
    assert not parking_service.confirm_departure(tid, OPERATOR)["success"]
    receipt = billing.record_payment(tid, 3000, quote["quote_id"], "cash", 5000, OPERATOR)[
        "receipt"
    ]
    assert receipt["change_amount"] == 2000
    assert not parking_service.vehicle_entry("59B122222", rfid_uid="000A")["success"]
    assert not parking_service.vehicle_entry("59B112345")["success"]
    departure = at("23:09")
    with ThreadPoolExecutor(2) as workers:
        results = list(
            workers.map(lambda _: parking_service.confirm_departure(tid, OPERATOR), range(2))
        )
    assert all(r == {"success": True, "departed_at": departure} for r in results)
    assert billing.get_finance(tid)["receipt"] == receipt
    with sqlite3.connect(store) as conn:
        assert conn.execute(
            "SELECT status, resolution_note, resolved_by, exit_time, fee_cutoff_at, departed_at FROM parking_logs WHERE ticket_id=?",
            (tid,),
        ).fetchone() == (
            "COMPLETED",
            "Đã đối chiếu ảnh",
            OPERATOR.username,
            "2026-11-19T22:59:00+07:00",
            cutoff,
            departure,
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM parking_events WHERE event_type='VEHICLE_DEPARTED'"
            ).fetchone()[0]
            == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM audit_logs WHERE action='vehicle.departure'"
            ).fetchone()[0]
            == 1
        )
    assert parking_service.lookup_rfid_ticket("000A") is None
    assert parking_service.vehicle_entry("59B112345", rfid_uid="000A")["success"]


def test_recheck_rejected_rfid_preserves_evidence_and_card_until_new_exit(store):
    enable()
    tid = parking_service.vehicle_entry("59B112345", rfid_uid="000A")["ticket_id"]

    def recheck():
        return parking_service.resolve_review_ticket(
            tid, "RECHECK_EXIT", OPERATOR, "Khách quay lại"
        )

    assert not recheck()["success"]
    parking_service.vehicle_exit(tid, "59B119999", image_path="first.png", rfid_uid="000A")
    assert not recheck()["success"]
    parking_service.resolve_review_ticket(tid, "REJECT_EXIT", OPERATOR, "Sai xe")
    with pytest.raises(ValidationError):
        parking_service.resolve_review_ticket(tid, "RECHECK_EXIT", OPERATOR, " ")
    with ThreadPoolExecutor(2) as pool:
        results = [f.result() for f in [pool.submit(recheck), pool.submit(recheck)]]
    assert sum(r["success"] for r in results) == 1
    attempt = next(r["attempt_id"] for r in results if r["success"])
    archived = rejected_exit_snapshot(tid, attempt, store)
    assert archived["exit_image_path"] == "first.png"
    assert archived["resolution_note"] == "Sai xe"
    assert archived["plate_exit"] != parking_service.lookup_rfid_ticket("000A")["plate_entry"]
    assert rejected_exit_snapshot("another", attempt, store) is None
    assert parking_service.lookup_rfid_ticket("000A")["status"] == "IN_PARKING"
    assert not billing.get_finance(tid)["payable"]
    assert not parking_service.vehicle_entry("59B100005", rfid_uid="000A")["success"]
    assert not parking_service.vehicle_exit(tid, "59B112345", rfid_uid="000B")["success"]
    second = parking_service.vehicle_exit(tid, "59B112345", image_path="new.png", rfid_uid="000A")
    assert (second["status"], second["match_result"]) == ("EXIT_APPROVED", "MATCH")
    with sqlite3.connect(store) as conn:
        assert conn.execute("SELECT count(*) FROM rejected_exit_attempts").fetchone()[0] == 1
        assert (
            conn.execute(
                "SELECT count(*) FROM parking_events WHERE event_type='EXIT_REOPENED'"
            ).fetchone()[0]
            == 1
        )


def test_qr_roundtrip_stable_and_not_a_ticket_authorization(store):
    tid = ticket(store, complete=False)
    first = billing.ticket_pass(tid)
    second = billing.ticket_pass(tid)
    assert first["qr_payload"] == second["qr_payload"]
    assert tid not in first["qr_payload"] and "59-B1" not in first["qr_payload"]
    assert billing.lookup_qr(first["qr_payload"])["ticket_id"] == tid
    with Image.open(io.BytesIO(base64.b64decode(first["qr_image"].split(",")[1]))) as image:
        assert image.format == "PNG" and image.width > 200
    with pytest.raises(billing.BillingError):
        billing.lookup_qr("https://example.com/" + tid)
    assert billing.lookup_qr(first["qr_payload"])["status"] == "IN_PARKING"


@pytest.mark.parametrize("status", ["IN_PARKING", "NEEDS_REVIEW", "CANCELLED"])
def test_payments_require_completed_tickets(store, status):
    enable()
    tid = ticket(store)
    with sqlite3.connect(store) as conn:
        conn.execute("UPDATE parking_logs SET status=? WHERE ticket_id=?", (status, tid))
    with pytest.raises(billing.BillingError):
        billing.record_payment(tid, 4000, "0" * 64, "cash", 5000, OPERATOR)


def test_atomic_idempotent_payment_and_audit(store):
    enable()
    tid = ticket(store)
    quote = billing.get_finance(tid)

    def pay():
        return billing.record_payment(
            tid, quote["amount"], quote["quote_id"], "cash", 5000, OPERATOR
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        receipts = list(pool.map(lambda _: pay(), range(4)))
    assert len({row["receipt"]["receipt_id"] for row in receipts}) == 1
    assert sum(not row["already_paid"] for row in receipts) == 1
    assert receipts[0]["receipt"]["change_amount"] == 1000
    with sqlite3.connect(store) as conn:
        assert conn.execute("SELECT count(*) FROM parking_payments").fetchone()[0] == 1
        assert (
            conn.execute(
                "SELECT count(*) FROM audit_logs WHERE action='payment.record'"
            ).fetchone()[0]
            == 1
        )
    assert billing.get_finance(tid)["state"] == "paid"


def test_payment_rejects_stale_quotes_underpayment_and_viewers(store):
    enable()
    tid = ticket(store)
    quote = billing.get_finance(tid)
    for amount, token, received, actor in [
        (1, quote["quote_id"], 5000, OPERATOR),
        (4000, "0" * 64, 5000, OPERATOR),
        (4000, quote["quote_id"], 3000, OPERATOR),
        (4000, quote["quote_id"], 5000, VIEWER),
    ]:
        with pytest.raises(billing.BillingError):
            billing.record_payment(tid, amount, token, "cash", received, actor)


def test_migration_preserves_old_tickets_and_does_not_apply_current_prices(store):
    with sqlite3.connect(store) as conn:
        conn.execute(
            "INSERT INTO parking_logs(ticket_id,plate_entry,entry_time,status) VALUES('OLD','59-B1 123.45',?,'IN_PARKING')",
            (BASE,),
        )
    init_db(store)
    first = billing.ticket_pass("OLD")
    init_db(store)
    assert billing.ticket_pass("OLD")["qr_payload"] == first["qr_payload"]
    assert first["finance"]["amount"] is None


def test_api_permissions_payload_validation_and_lookup(store):
    enable()
    tid = ticket(store)
    client = TestClient(api_main.app)
    assert client.get(f"/tickets/{tid}/pass").status_code == 401
    api_main.app.dependency_overrides[api_main.require_bearer_user] = lambda: VIEWER
    try:
        result = client.get(f"/tickets/{tid}/pass")
        assert result.status_code == 200 and result.headers["cache-control"] == "private, no-store"
        assert (
            client.post("/tickets/lookup-qr", data={"payload": result.json()["qr_payload"]}).json()[
                "ticket"
            ]["ticket_id"]
            == tid
        )
        assert client.get("/pricing").status_code == 403
        quote = billing.get_finance(tid)
        payload = {
            "amount": quote["amount"],
            "quote_id": quote["quote_id"],
            "method": "cash",
            "received_amount": 5000,
        }
        assert client.post(f"/tickets/{tid}/payment", json=payload).status_code == 403
        api_main.app.dependency_overrides[api_main.require_bearer_user] = lambda: OPERATOR
        assert (
            client.post(f"/tickets/{tid}/payment", json={**payload, "amount": 1.2}).status_code
            == 422
        )
        assert client.post(f"/tickets/{tid}/payment", json=payload).status_code == 200
    finally:
        api_main.app.dependency_overrides.clear()
