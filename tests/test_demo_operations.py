import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier

import pytest
from fastapi.testclient import TestClient

import api.main as api
from backend import billing
from backend import demo_operations as demo
from backend import demo_shifts as shifts
from backend import parking_service as parking
from backend.auth import AuthUser
from backend.db import init_db

ADMIN = AuthUser("fixture-admin", "admin")
OP = AuthUser("fixture-guard", "operator")
PLATE = "59-B1 321.45"


@pytest.fixture
def database(tmp_path, monkeypatch):
    path = tmp_path / "fixture.db"
    monkeypatch.setenv("ITS_DEMO_OFFLINE", "true")
    for module in [parking, billing, demo]:
        monkeypatch.setattr(module, "DB_PATH", path)
    init_db(path)
    demo.initialize_demo()
    return path


def tariff():
    item = next(x for x in billing.get_tariffs() if x["vehicle_type"] == "motorcycle")
    billing.set_tariff(
        "motorcycle",
        {
            **billing.SAMPLE_TARIFFS["motorcycle"],
            "revision": item["revision"],
            "enabled": True,
            "mode": "flat",
            "flat_amount": 3000,
            "grace_minutes": 0,
        },
        ADMIN,
    )


def test_customer_screen_follows_only_current_approved_fee(database, tmp_path):
    from backend.lane_display import LaneDisplay

    screen = LaneDisplay()
    screen.configure("http://127.0.0.1:9002", tmp_path / ".lane-display-key")
    tariff()
    tid = parking.vehicle_entry(PLATE, lane_id="V1", rfid_uid="00A1")["ticket_id"]
    with pytest.raises(billing.BillingError):
        screen.select(tid, OP)
    with sqlite3.connect(database) as conn:
        conn.execute(
            "UPDATE parking_logs SET entry_time=? WHERE ticket_id=?",
            ((billing.now() - timedelta(minutes=2)).isoformat(), tid),
        )
    assert parking.vehicle_exit(tid, PLATE, rfid_uid="00A1")["status"] == "EXIT_APPROVED"
    shown = screen.select(tid, OP)
    assert (
        shown["amount"] == 3000
        and shown["demo"]
        and shown["qr_image"].startswith("data:image/png;")
    )
    assert screen.select(tid, OP) == shown
    with pytest.raises(billing.BillingError):
        screen.select("another-ticket", OP)
    screen.stop(tid, "stale-code")
    assert screen.snapshot() == shown
    screen.stop(tid, shown["code"])
    assert screen.snapshot() == {"state": "idle"}
    new = screen.select(tid, OP)
    with pytest.raises(billing.BillingError):
        screen.simulate(tid, shown["code"], OP)
    for _ in range(2):
        assert screen.simulate(tid, new["code"], OP) == {
            "state": "paid",
            "amount": 3000,
            "demo": True,
        }
    assert available("V1") == 0 and parking.lookup_rfid_ticket("00A1")["ticket_id"] == tid
    with sqlite3.connect(database) as conn:
        assert (
            conn.execute(
                "SELECT COUNT(*) FROM parking_payments WHERE ticket_id=?", (tid,)
            ).fetchone()[0]
            == 1
        )
    assert parking.confirm_departure(tid, OP)["success"] and available("V1") == 1


def available(lane):
    return next(item["available"] for item in demo.lane_overview()["items"] if item["lane"] == lane)


def test_two_lanes_compete_for_one_space_and_departure_releases_it_once(database):
    start = Barrier(2)

    def issue(i):
        start.wait(timeout=5)
        try:
            return parking.vehicle_entry(f"59-B1 321.4{i}", lane_id=f"V{i}")
        except billing.BillingError as exc:
            assert "đã đầy" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        winners = [r for r in pool.map(issue, [1, 2]) if r]
    assert len(winners) == 1
    winner = winners[0]
    tid, plate = winner["ticket_id"], winner["plate_entry"]
    assert not parking.vehicle_entry(plate, lane_id="V3")["success"]
    assert available("V1") == available("V2") == 0
    with pytest.raises(billing.BillingError, match="tạm đóng"):
        parking.vehicle_entry(PLATE, lane_id="V4")
    with pytest.raises(billing.BillingError, match="không hợp lệ"):
        parking.vehicle_entry(PLATE, lane_id="unknown")
    assert parking.vehicle_entry(PLATE, lane_id="V3")["zone"] == "B"
    assert parking.vehicle_exit(tid, plate)["status"] == "EXIT_APPROVED"
    assert available("V2") == 0
    for _ in range(2):
        assert parking.confirm_departure(tid, OP)["success"]
        assert available("V2") == 1
    assert available("V3") == 7
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM demo_assignments").fetchone()[0] == 2
        assert conn.execute(
            "SELECT lane,zone FROM demo_assignments WHERE ticket_id=?", (tid,)
        ).fetchone() == (winner["lane"], "A")


def test_historical_visits_without_lane_are_reported_separately(database):
    with sqlite3.connect(database) as conn:
        conn.execute("INSERT INTO parking_logs(ticket_id,status) VALUES ('legacy','IN_PARKING')")
    overview = demo.lane_overview()
    assert overview["unassigned"] == 1 and available("V1") == 1
    demo.initialize_demo()
    assert demo.lane_overview() == overview


def test_failed_issue_rolls_back_assignment(database):
    with pytest.raises(billing.BillingError, match="biểu phí"):
        parking.vehicle_entry(PLATE, lane_id="V1", rfid_uid="00A1")
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT COUNT(*) FROM demo_assignments").fetchone()[0] == 0
    assert available("V1") == 1


def test_lost_card_approved_on_original_ticket_requires_new_card_payment_and_departure(database):
    tariff()
    ticket = parking.vehicle_entry(PLATE, lane_id="V1", rfid_uid="00A1")["ticket_id"]
    other = parking.vehicle_entry("59-B1 321.46", rfid_uid="00A2")["ticket_id"]
    intake = ("intake-1", PLATE, "R1", "Khách thử báo mất thẻ", ticket, OP)
    case = demo.open_case(*intake)
    assert demo.open_case(*intake) == case
    assert case["opened_by"] == OP.username and case["opened_at"]
    with pytest.raises(billing.BillingError, match="hồ sơ"):
        parking.vehicle_exit(ticket, PLATE, rfid_uid="00A1")

    def decide(uid, tid=ticket, user=ADMIN):
        return demo.decide_case(
            case["id"], "APPROVED", "Đã kiểm tra ảnh và chứng từ giả", tid, uid, user
        )

    with pytest.raises(billing.BillingError, match="quản trị viên"):
        decide("00BF", user=OP)
    with pytest.raises(billing.BillingError, match="khớp hồ sơ"):
        decide("00BF", tid=other)
    with pytest.raises(billing.BillingError, match="đang dùng"):
        decide("00A2")
    assert decide("00BF")["status"] == "APPROVED"
    with pytest.raises(billing.BillingError, match="kết luận"):
        decide("00BF")
    assert not parking.lookup_rfid_ticket("00A1")
    assert parking.lookup_rfid_ticket("00BF")["ticket_id"] == ticket
    for uid in (None, "00A1"):
        assert not parking.vehicle_exit(ticket, PLATE, rfid_uid=uid)["success"]
    assert parking.vehicle_exit(ticket, PLATE, rfid_uid="00BF")["status"] == "EXIT_APPROVED"
    assert not parking.confirm_departure(ticket, OP)["success"]
    quote = billing.get_finance(ticket)
    billing.record_payment(ticket, quote["amount"], quote["quote_id"], "cash", 10000, OP)
    assert available("V1") == 0
    assert parking.confirm_departure(ticket, OP)["success"]
    assert available("V1") == 1
    with pytest.raises(billing.BillingError, match="bị khóa"):
        parking.vehicle_entry(PLATE, rfid_uid="00A1")
    assert parking.vehicle_entry(PLATE, rfid_uid="00BF")["success"]
    with sqlite3.connect(database) as conn:
        events = list(
            conn.execute(
                "SELECT event_type,details_json FROM parking_events WHERE ticket_id=? AND event_type LIKE 'LOST_CARD_%' ORDER BY id",
                (ticket,),
            )
        )
        assert [e[0] for e in events] == ["LOST_CARD_REPORTED", "LOST_CARD_DECIDED"]
        public = json.dumps([events, demo.list_cases()])
        assert "00BF" not in public and "00A1" not in public


def test_rejected_or_unlinked_case_does_not_issue_a_card(database):
    tariff()
    unknown = demo.open_case("unknown", "59-B1 321.49", "R2", "Chưa thấy vé", None, OP)
    assert unknown["ticket_id"] is None
    with pytest.raises(billing.BillingError, match="đúng lượt"):
        demo.decide_case(unknown["id"], "APPROVED", "Giả lập", "no-ticket", "00BF", ADMIN)
    ticket = parking.vehicle_entry(PLATE, rfid_uid="00A1")["ticket_id"]
    case = demo.open_case("known", PLATE, "R2", "Khách thử báo mất", None, OP)
    assert case["ticket_id"] == ticket
    with pytest.raises(billing.BillingError, match="hồ sơ mở"):
        demo.open_case("new-key", PLATE, "R1", "Đã lập", ticket, OP)
    result = demo.decide_case(case["id"], "REJECTED", "Đã tìm lại thẻ", None, None, ADMIN)
    assert result["decided_by"] == ADMIN.username and result["decided_at"]
    assert parking.vehicle_exit(ticket, PLATE, rfid_uid="00A1")["success"]


def test_demo_only_and_http_authorization(database, monkeypatch):
    client = TestClient(api.app)
    role = OP
    api.app.dependency_overrides[api.require_bearer_user] = lambda: role
    try:
        assert client.get("/demo/lanes").status_code == 200
        assert client.get("/demo/shifts").status_code == 200
        assert (
            client.post(
                "/demo/lost-cards/1/decision", data={"decision": "REJECTED", "note": "x"}
            ).status_code
            == 403
        )
        role = AuthUser("fixture-viewer", "viewer")
        assert client.get("/demo/shifts").status_code == 403
        assert (
            client.post("/demo/shifts", data={"previous_id": 0, "opening_cash": 0}).status_code
            == 403
        )
        assert client.post("/demo/shifts/1/close", data={"counted_cash": 0}).status_code == 403
        assert client.get("/demo/lost-cards").status_code == 403
        monkeypatch.delenv("ITS_DEMO_OFFLINE")
        role = OP
        assert client.get("/demo/shifts").status_code == 404
        assert client.get("/demo/lanes").status_code == 404
    finally:
        api.app.dependency_overrides.pop(api.require_bearer_user)


@pytest.mark.parametrize("uid", [None, "00AC"])
def test_paid_vehicle_crosses_during_next_shift(database, monkeypatch, uid):
    time = "21:00"

    def now():
        return datetime.fromisoformat(f"2026-11-21T{time}:00+07:00")

    monkeypatch.setattr(billing, "now", now)
    monkeypatch.setattr(parking, "_utc_like_timestamp", lambda: now().isoformat())
    tariff()
    first = shifts.open_shift(0, 50000, OP)
    tid = parking.vehicle_entry(PLATE, rfid_uid=uid, lane_id="V1")["ticket_id"]
    time = "21:58"
    assert parking.vehicle_exit(tid, PLATE, rfid_uid=uid)["status"] == "EXIT_APPROVED"
    quote = billing.get_finance(tid)

    def pay(actor):
        return billing.record_payment(tid, 3000, quote["quote_id"], "cash", 10000, actor)

    time = "21:59"
    with pytest.raises(billing.BillingError, match="nhận ca"):
        pay(ADMIN)
    receipt = pay(OP)["receipt"]
    assert receipt["change_amount"] == 7000 and receipt["paid_at"] == now().isoformat()
    time = "22:00"
    with pytest.raises(billing.BillingError, match="Chỉ người"):
        shifts.close_shift(first, 53000, "", ADMIN)
    with pytest.raises(billing.BillingError, match="lệch"):
        shifts.close_shift(first, 52000, "", OP)
    shifts.close_shift(first, 53000, "", OP)
    shifts.close_shift(first, 53000, "", OP)
    with pytest.raises(billing.BillingError, match="nhận ca"):
        parking.confirm_departure(tid, OP)
    with pytest.raises(billing.BillingError, match="khớp"):
        shifts.open_shift(first, 52000, ADMIN)
    second = shifts.open_shift(first, 53000, ADMIN)
    with pytest.raises(billing.BillingError, match="đã thay đổi"):
        shifts.open_shift(first, 53000, OP)
    board = shifts.overview()
    b, a = board["shifts"]
    assert (a["received_by"], a["received_at"]) == (ADMIN.username, now().isoformat())
    assert a["waiting_at_close"] == board["waiting"]
    (waiting,) = board["waiting"]
    assert (waiting["ticket_id"], waiting["receipt_id"], waiting["paid_shift"]) == (
        tid,
        receipt["receipt_id"],
        first,
    )
    assert available("V1") == 0 and pay(ADMIN)["already_paid"]
    if uid:
        assert parking.lookup_rfid_ticket(uid)["ticket_id"] == tid
    assert billing.ticket_pass(tid)["ticket"]["departed_at"] is None
    time = "22:01"
    for _ in range(2):
        assert parking.confirm_departure(tid, ADMIN)["departed_at"] == now().isoformat()
    board = shifts.overview()
    b, a = board["shifts"]
    assert (a["cash"], a["receipts"], a["departures"]) == (3000, 1, 0)
    assert (b["cash"], b["receipts"], b["departures"]) == (0, 0, 1)
    assert board["waiting"] == [] and a["waiting_at_close"] == [waiting]
    assert available("V1") == 1
    detail = billing.ticket_pass(tid)
    assert detail["ticket"]["shifts"] == {"payment": first, "departure": second}
    assert (
        detail["ticket"]["status"] == "COMPLETED"
        and detail["finance"]["receipt"]["receipt_id"] == receipt["receipt_id"]
    )
    if uid:
        assert parking.vehicle_entry(PLATE, rfid_uid=uid, lane_id="V1")["success"]


def test_shift_close_with_explained_difference_and_simultaneous_takeover(database):
    first = shifts.open_shift(0, 10000, OP)
    shifts.close_shift(first, 9000, "Thiếu 1.000đ khi kiểm quỹ", OP)
    start = Barrier(2)

    def receive(actor):
        start.wait(timeout=5)
        try:
            return shifts.open_shift(first, 9000, actor)
        except billing.BillingError as exc:
            assert "đã thay đổi" in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert len([n for n in pool.map(receive, [OP, ADMIN]) if n]) == 1
    current, closed = shifts.overview()["shifts"]
    assert current["opening_cash"] == 9000
    assert closed["expected_cash"] == 10000 and closed["counted_cash"] == 9000
    assert closed["difference_note"] and closed["received_by"] == current["cashier"]


@pytest.fixture
def paid_visit(database, monkeypatch):
    """23:58 entry and 23:59 checkout; the receipt belongs to the first cashier."""
    tariff()
    shift = shifts.open_shift(0, 50000, OP)
    clock = ["2026-11-21T23:58:00+07:00"]
    monkeypatch.setattr(parking, "_utc_like_timestamp", lambda: clock[0])
    monkeypatch.setattr(billing, "now", lambda: datetime.fromisoformat(clock[0]))

    def issue(uid=None):
        tid = parking.vehicle_entry(PLATE, rfid_uid=uid, lane_id="V1")["ticket_id"]
        clock[0] = "2026-11-21T23:59:00+07:00"
        assert parking.vehicle_exit(tid, PLATE, rfid_uid=uid)["status"] == "EXIT_APPROVED"
        quote = billing.get_finance(tid)
        result = billing.record_payment(tid, 3000, quote["quote_id"], "cash", 10000, OP)
        assert result["receipt"]["change_amount"] == 7000
        assert billing.record_payment(tid, 3000, quote["quote_id"], "cash", 10000, OP)[
            "already_paid"
        ]
        return tid, result["receipt"]["receipt_id"], quote["quote_id"]

    return shift, clock, issue


def concurrent_calls(*jobs):
    gate = Barrier(len(jobs))

    def run(job):
        gate.wait(timeout=5)
        try:
            return job()
        except billing.BillingError:
            return "blocked"

    with ThreadPoolExecutor(max_workers=len(jobs)) as pool:
        return list(pool.map(run, jobs))


def test_drawer_reject_recount_approve_and_simultaneous_accept(paid_visit):
    shift, _, issue = paid_visit
    issue()
    shifts.close_shift(shift, 53000, "", OP)
    args = shift, "count-b", 52000, "Đếm lại quỹ", ADMIN
    case = shifts.dispute_cash(*args)
    assert shifts.dispute_cash(*args) == case
    with pytest.raises(billing.BillingError):
        shifts.open_shift(shift, 53000, ADMIN)
    with pytest.raises(billing.BillingError):
        shifts.resolve_cash(case, 52000, "Kiểm lại", OP)
    shifts.resolve_cash(case, None, "Đếm lại lần hai", ADMIN, decision="reject")
    case = shifts.dispute_cash(shift, "recount", 52000, "Đếm lần hai", OP)
    for _ in range(2):
        shifts.resolve_cash(case, 52000, "Kiểm kê tại quầy", ADMIN)
    jobs = [lambda actor=a: shifts.open_shift(shift, 52000, actor) for a in (ADMIN, OP)]
    assert concurrent_calls(*jobs).count("blocked") == 1
    current, original = shifts.overview()["shifts"]
    assert (current["opening_cash"], original["counted_cash"], original["expected_cash"]) == (
        52000,
        53000,
        53000,
    )
    assert [r["outcome"] for r in original["disputes"]] == ["approve", "reject"]
    winner = ADMIN if current["cashier"] == ADMIN.username else OP
    with pytest.raises(billing.BillingError):
        shifts.open_shift(shift, 52000, winner)
    assert len(shifts.overview()["shifts"]) == 2


@pytest.mark.parametrize("kind", ["void_cash", "refund_cash"])
@pytest.mark.parametrize("later", [False, True])
def test_cash_correction_retry_archive_recollect(database, paid_visit, kind, later):
    from backend import demo_corrections as corrections

    shift, _, issue = paid_visit
    tid, rid, old_quote = issue("00AC")
    cashier = OP
    if later:
        shifts.close_shift(shift, 53000, "", OP)
        opening = 53000
        if kind == "void_cash":
            opening = 50000
            diff = shifts.dispute_cash(shift, "recount", opening, "Chưa nhận tiền", ADMIN)
            shifts.resolve_cash(diff, opening, "Đã kiểm", ADMIN)
        active = shifts.open_shift(shift, opening, ADMIN)
        cashier = ADMIN
    else:
        active = shift
    args = tid, kind, rid, "req-1", "Kiểm tra tiền", OP
    case = corrections.request_case(*args)
    assert corrections.request_case(*args) == case
    with pytest.raises(billing.BillingError, match="đính chính"):
        parking.confirm_departure(tid, cashier)
    with pytest.raises(billing.BillingError, match="đính chính"):
        demo.open_case("lost", PLATE, "R1", "Thử giao nhau", tid, OP)
    with pytest.raises(billing.BillingError):
        corrections.act(case, "approve", "Không đủ quyền", OP)
    for _ in range(2):
        corrections.act(case, "approve", "Đã kiểm", ADMIN)
    if kind == "refund_cash":
        assert shifts.overview()["shifts"][0]["expected_cash"] == 53000
        with pytest.raises(billing.BillingError):
            corrections.act(case, "payout", "Sai ca", cashier, active + 1)

        def pay():
            return corrections.act(case, "payout", "Đã trả đủ", cashier, active)

        assert concurrent_calls(pay, pay) == [None, None]
    with sqlite3.connect(database) as conn:
        events = dict(
            conn.execute(
                "SELECT event_type,count(*) FROM parking_events WHERE ticket_id=? GROUP BY event_type",
                (tid,),
            )
        )
        assert (
            events["PAYMENT_RECORDED"]
            == events["CORRECTION_REQUESTED"]
            == events["CORRECTION_APPLIED"]
            == 1
        )
        assert (
            conn.execute(
                "SELECT count(*) FROM parking_payments WHERE ticket_id=?", (tid,)
            ).fetchone()[0]
            == 0
        )
    board = shifts.overview()["shifts"][0]
    assert board["expected_cash"] == 50000
    assert board["refunded"] == (3000 if kind == "refund_cash" else 0)
    if later and kind == "void_cash":
        original = shifts.overview()["shifts"][1]
        assert (original["voided_after_close"], original["totals_at_close"]["expected_cash"]) == (
            3000,
            53000,
        )
    data = billing.ticket_pass(tid)
    (saved,) = data["ticket"]["corrections"]["cases"]
    assert saved["receipt"]["receipt_id"] == rid and saved["receipt"]["received_amount"] == 10000
    assert data["finance"]["state"] == "unpaid" and available("V1") == 0
    assert parking.lookup_rfid_ticket("00AC")["ticket_id"] == tid
    assert not parking.confirm_departure(tid, cashier, case)["success"]
    with pytest.raises(billing.BillingError):
        billing.record_payment(tid, 3000, old_quote, "cash", 10000, cashier)
    new = billing.record_payment(tid, 3000, data["finance"]["quote_id"], "cash", 10000, cashier)
    assert new["receipt"]["receipt_id"] != rid
    with pytest.raises(billing.BillingError):
        billing.record_payment(tid, 3000, old_quote, "cash", 10000, cashier)
    assert billing.record_payment(tid, 3000, data["finance"]["quote_id"], "cash", 10000, cashier)[
        "already_paid"
    ]
    assert shifts.overview()["shifts"][0]["expected_cash"] == 53000
    assert parking.confirm_departure(tid, cashier, case)["success"]
    assert available("V1") == 1


def test_refund_completed_cross_shift_keeps_receipt_and_reports_net(
    database, paid_visit, monkeypatch
):
    from backend import demo_corrections as corrections

    shift, clock, issue = paid_visit
    tid, rid, _ = issue()
    assert parking.confirm_departure(tid, OP)["success"]
    rejected = corrections.request_case(tid, "refund_cash", rid, "no", "Yêu cầu", OP)
    corrections.act(rejected, "reject", "Thiếu căn cứ", ADMIN)
    case = corrections.request_case(tid, "refund_cash", rid, "yes", "Đủ căn cứ", OP)
    corrections.act(case, "approve", "Duyệt hoàn", ADMIN)
    shifts.close_shift(shift, 53000, "", OP)
    clock[0] = "2026-11-22T00:01:00+07:00"
    second = shifts.open_shift(shift, 53000, ADMIN)
    with pytest.raises(billing.BillingError):
        corrections.act(case, "payout", "Sai người", OP, second)
    corrections.act(case, "payout", "Trả đủ", ADMIN, second)
    data = billing.ticket_pass(tid)
    assert data["ticket"]["status"] == "COMPLETED" and available("V1") == 1
    assert (
        data["finance"]["state"],
        data["finance"]["amount"],
        data["finance"]["receipt"]["receipt_id"],
    ) == ("refunded", 0, rid)
    (item,) = billing.payment_overview(payment_state="refunded")["items"]
    assert (item["amount"], item["receipt_id"]) == (0, rid)
    assert shifts.overview()["shifts"][0]["expected_cash"] == 50000
    from scripts import operational_report

    monkeypatch.setattr(operational_report, "DB_PATH", database)
    before, after = operational_report.read_daily_report()
    assert (
        before["cash_recorded"],
        before["exits"],
        after["cash_refunded"],
        after["net_cash_receipts"],
        after["exits"],
    ) == (3000, 1, 3000, -3000, 0)


@pytest.mark.parametrize("uid", [None, "00AC"])
def test_reverse_departure_midnight_and_stale_tab(database, paid_visit, uid, monkeypatch):
    from backend import demo_corrections as corrections
    from scripts import operational_report

    shift, clock, issue = paid_visit
    tid, rid, _ = issue(uid)
    assert parking.confirm_departure(tid, OP)["success"]
    key = billing.ticket_pass(tid)["ticket"]["corrections"]["departure_event"]
    case = corrections.request_case(tid, "departure", str(key), "reopen", "Xe còn ở làn", OP)
    shifts.close_shift(shift, 53000, "", OP)
    clock[0] = "2026-11-22T00:03:00+07:00"
    shifts.open_shift(shift, 53000, ADMIN)
    corrections.act(case, "approve", "Đã kiểm tra tại làn", ADMIN)
    with pytest.raises(billing.BillingError):
        parking.confirm_departure(tid, ADMIN)
    detail = billing.ticket_pass(tid)
    assert detail["ticket"]["status"] == "EXIT_APPROVED" and detail["ticket"]["departed_at"] is None
    assert detail["finance"]["receipt"]["receipt_id"] == rid and available("V1") == 0
    if uid:
        assert parking.lookup_rfid_ticket(uid)["ticket_id"] == tid
    monkeypatch.setattr(operational_report, "DB_PATH", database)
    assert sum(d["exits"] for d in operational_report.read_daily_report()) == 0
    for _ in range(2):
        assert parking.confirm_departure(tid, ADMIN, case)["departed_at"] == clock[0]
    new, old = shifts.overview()["shifts"]
    assert (
        old["totals_at_close"]["departures"],
        old["departures"],
        old["corrected_exits"],
        new["departures"],
    ) == (1, 0, 1, 1)
    assert [(day["date"], day["exits"]) for day in operational_report.read_daily_report()] == [
        ("2026-11-21", 0),
        ("2026-11-22", 1),
    ]
    assert available("V1") == 1


@pytest.mark.parametrize("conflict", ["full", "rfid", "plate", "retired"])
def test_departure_conflict_rolls_back(database, paid_visit, conflict):
    from backend import demo_corrections as corrections

    _, _, issue = paid_visit
    tid, _, _ = issue("00AC")
    parking.confirm_departure(tid, OP)
    key = billing.ticket_pass(tid)["ticket"]["corrections"]["departure_event"]
    case = corrections.request_case(tid, "departure", str(key), "reopen", "Kiểm tra", OP)
    plate = PLATE if conflict == "plate" else "59-B1 321.46"
    uid = "00AC" if conflict in {"rfid", "retired"} else None
    new = parking.vehicle_entry(plate, lane_id="V1" if conflict == "full" else "V3", rfid_uid=uid)[
        "ticket_id"
    ]
    if conflict == "retired":
        lost = demo.open_case("lost", plate, "R1", "Mất thẻ", new, OP)
        demo.decide_case(lost["id"], "APPROVED", "Đối chiếu", new, "00BF", ADMIN)
    reason = {"full": "chỗ trống", "rfid": "Thẻ RFID", "plate": "Biển số", "retired": "bị khóa"}[
        conflict
    ]
    with pytest.raises(billing.BillingError, match=reason):
        corrections.act(case, "approve", "Kiểm tra xung đột", ADMIN)
    assert billing.ticket_pass(tid)["ticket"]["status"] == "COMPLETED"
    assert billing.ticket_pass(new)["ticket"]["status"] == "IN_PARKING"
    assert corrections.pending()[0]["status"] == "PENDING"
    assert available("V1") == (0 if conflict == "full" else 1)


def test_pending_void_and_departure_are_serialized(paid_visit):
    from backend import demo_corrections as corrections

    _, _, issue = paid_visit
    tid, rid, _ = issue()
    results = concurrent_calls(
        lambda: parking.confirm_departure(tid, OP),
        lambda: corrections.request_case(tid, "void_cash", rid, "race", "Chưa cầm tiền", OP),
    )
    assert results.count("blocked") == 1
    detail = billing.ticket_pass(tid)
    pending = bool(corrections.pending())
    assert detail["ticket"]["status"] == ("EXIT_APPROVED" if pending else "COMPLETED")
    assert detail["finance"]["receipt"]["receipt_id"] == rid
    assert shifts.overview()["shifts"][0]["expected_cash"] == 53000
    assert available("V1") == int(not pending)


def test_pre_correction_database_reopens_and_discloses_cases_by_role(database, paid_visit):
    from backend import demo_corrections as corrections

    shift, _, issue = paid_visit
    tid, rid, _ = issue()
    parking.confirm_departure(tid, OP)
    shifts.close_shift(shift, 53000, "", OP)
    with sqlite3.connect(database) as conn:
        # Model a disposable, pre-correction schema containing an existing receipt and closed shift.
        conn.execute("DROP TABLE demo_corrections")
        conn.execute("DROP TABLE demo_drawer_disputes")
        conn.execute("ALTER TABLE demo_shifts DROP COLUMN totals_at_close")
    demo.initialize_demo()
    demo.initialize_demo()
    detail = billing.ticket_pass(tid)
    assert (
        detail["ticket"]["status"] == "COMPLETED"
        and detail["finance"]["receipt"]["receipt_id"] == rid
    )
    (first,) = shifts.overview()["shifts"]
    assert first["counted_cash"] == 53000 and first["receipts"] == 1 and first["departures"] == 1
    case = corrections.request_case(
        tid, "refund_cash", rid, "historical", "Đối chiếu phiếu gốc", OP
    )
    viewer = AuthUser("fixture-reader", "viewer")
    role = viewer
    client = TestClient(api.app)
    api.app.dependency_overrides[api.require_bearer_user] = lambda: role
    try:
        assert "corrections" not in client.get(f"/tickets/{tid}/pass").json()["ticket"]
        assert client.get("/demo/corrections").status_code == 403
        assert (
            client.post(
                f"/demo/corrections/{case}/action", data={"action": "approve", "note": "x"}
            ).status_code
            == 403
        )
        role = OP
        assert (
            client.post(
                f"/demo/corrections/{case}/action", data={"action": "approve", "note": "x"}
            ).status_code
            == 403
        )
        assert client.get("/demo/corrections").json()["items"][0]["id"] == case
        role = ADMIN
        assert (
            client.post(
                f"/demo/corrections/{case}/action",
                data={"action": "reject", "note": "Đã kiểm lịch sử"},
            ).status_code
            == 200
        )
        assert client.get(f"/tickets/{tid}/pass").json()["finance"]["receipt"]["receipt_id"] == rid
    finally:
        api.app.dependency_overrides.pop(api.require_bearer_user)
