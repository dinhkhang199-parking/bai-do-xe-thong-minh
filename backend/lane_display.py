"""One customer-facing screen for the single checkout lane of this launcher."""

import secrets
import sqlite3
import threading
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta

from backend import billing, demo_corrections, demo_operations, mb_monitor, mb_payments


@dataclass
class PresentedOrder:
    ticket_id: str
    code: str
    amount: int
    quote_id: str
    image: str
    recipient: str
    expires: datetime
    demo: bool


class LaneDisplay:
    def __init__(self):
        self.url = ""
        self.token = ""
        self.active = None
        self.lock = threading.Lock()

    def configure(self, url, key_path):
        try:
            with key_path.open("x", encoding="ascii") as target:
                target.write(secrets.token_urlsafe(32))
        except FileExistsError:
            pass
        key = key_path.read_text(encoding="ascii").strip()
        if len(key) < 32:
            raise ValueError("Display pairing key is incomplete.")
        self.url = url
        self.token = key

    def pairing(self):
        if not self.url:
            raise billing.BillingError(
                "Khởi động ứng dụng với --display-host để ghép điện thoại.", 409
            )
        link = f"{self.url}/#{self.token}"
        return {"url": link, "qr_image": mb_payments._qr_image(link)}

    def _snapshot(self):
        order = self.active
        if not order:
            return {"state": "idle"}
        at = billing.now()
        with closing(sqlite3.connect(billing.DB_PATH)) as conn:
            conn.row_factory = sqlite3.Row
            conn.execute("BEGIN")
            ticket = billing._ticket(conn, order.ticket_id)
            quote = billing._finance(conn, ticket)
            receipt = quote.get("receipt") or {}
            if order.demo:
                paid = (
                    quote["state"] == "paid"
                    and receipt.get("method") == "transfer"
                    and receipt.get("amount") == order.amount
                )
                try:
                    demo_corrections.assert_no_pending(conn, order.ticket_id)
                    demo_operations.check_case_hold(conn, order.ticket_id)
                    valid = True
                except billing.BillingError:
                    valid = False
            else:
                paid = (
                    receipt.get("bank_order_code") == order.code
                    and receipt.get("verification") == "mb_verified"
                )
                valid = bool(
                    conn.execute(
                        "SELECT 1 FROM mb_orders WHERE code=? AND status='pending'", (order.code,)
                    ).fetchone()
                )
        if paid:
            if at < billing.timestamp(receipt["paid_at"]) + timedelta(seconds=8):
                return {"state": "paid", "amount": order.amount, "demo": order.demo}
        elif (
            valid
            and at < order.expires
            and ticket["status"] == "EXIT_APPROVED"
            and quote.get("quote_id") == order.quote_id
        ):
            return {
                "state": "pending",
                "amount": order.amount,
                "code": order.code,
                "recipient": order.recipient,
                "qr_image": order.image,
                "demo": order.demo,
            }
        self.active = None
        return {"state": "idle"}

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def for_ticket(self, ticket_id):
        with self.lock:
            if not self.active or self.active.ticket_id != ticket_id:
                return {"state": "idle"}
            state = self._snapshot()
            return {k: v for k, v in state.items() if k != "qr_image"}

    def select(self, ticket_id, actor):
        if not self.url:
            raise billing.BillingError("Màn hình khách chưa được bật.", 409)
        with self.lock:
            current = self._snapshot()
            if current["state"] == "pending":
                if self.active.ticket_id != ticket_id:
                    raise billing.BillingError(
                        f"Màn hình đang thu vé {self.active.ticket_id}. Hoàn tất hoặc dừng hiển thị vé đó trước.",
                        409,
                    )
                return current
            with billing.transaction() as conn:
                ticket = billing._ticket(conn, ticket_id)
                quote = billing._finance(conn, ticket)
                if (
                    ticket["status"] != "EXIT_APPROVED"
                    or not quote["payable"]
                    or not quote.get("amount")
                ):
                    raise billing.BillingError("Vé phải được duyệt xe ra và còn phí cần thu.", 409)
                demo = demo_operations.enabled()
                if demo:
                    demo_corrections.assert_no_pending(conn, ticket_id)
                    demo_operations.check_case_hold(conn, ticket_id)
            if demo:
                code = "DEMO-" + secrets.token_hex(8).upper()
                image = mb_payments._qr_image(f"DEMO ONLY | {quote['amount']} VND | {code}")
                expires = billing.now() + timedelta(minutes=15)
                recipient = "Mô phỏng tại quầy"
            else:
                order = mb_payments.create_order(ticket_id, actor)
                code, image, recipient = order["code"], order["qr_image"], order["account_name"]
                expires = billing.timestamp(order["expires_at"])
                mb_monitor.monitor.wake()
            self.active = PresentedOrder(
                ticket_id, code, quote["amount"], quote["quote_id"], image, recipient, expires, demo
            )
            return self._snapshot()

    def stop(self, ticket_id, code):
        with self.lock:
            if self.active and (self.active.ticket_id, self.active.code) == (ticket_id, code):
                self.active = None

    def simulate(self, ticket_id, code, actor):
        demo_operations.require_demo()
        with self.lock:
            state = self._snapshot()
            order = self.active
            if not order or not order.demo or (ticket_id, code) != (order.ticket_id, order.code):
                raise billing.BillingError("Mã mô phỏng đã thay đổi. Mở lại vé để kiểm tra.", 409)
            if state["state"] != "paid":
                billing.record_payment(
                    ticket_id, order.amount, order.quote_id, "transfer", order.amount, actor
                )
            return self._snapshot()


display = LaneDisplay()
