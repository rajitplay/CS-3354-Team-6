"""Tests for reserve, pay, hold expiry, handoff and card-data storage.

Covers FR-06, FR-07, FR-08, FR-10, QR-03, QR-05 and UC-03 / UC-04.
Every expected result comes from a P2 requirement or use-case step,
named in the comment above each test. No test talks to the real
Stripe API: Stripe's Session.retrieve is replaced with a fake.

Run from the repository root:  pytest tests/test_reservations.py -v
"""
import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest
import stripe
from sqlalchemy import inspect

from app import create_app
from app import models as models_module
from app import order_manager as om_module
from app.config import TestingConfig
from app.extensions import db
from app.models import (
    CampusHandoff,
    Listing,
    ListingStatus,
    Order,
    OrderStatus,
    User,
)
from app.order_manager import cancel_hold, create_hold, handle_payment_result
from app.services.payment import verify_payment

PASSWORD = "password123"
START = datetime(2026, 12, 11, 12, 0, 0, tzinfo=timezone.utc)


# ---------------------------------------------------------------- fixtures

@pytest.fixture
def app():
    app = create_app("testing")
    app.config["STRIPE_SECRET_KEY"] = "sk_test_fake_for_unit_tests"
    ctx = app.app_context()
    ctx.push()
    yield app
    db.session.remove()
    db.drop_all()
    ctx.pop()


@pytest.fixture
def clock(monkeypatch):
    """A controllable clock, so the 10-minute hold can be tested in
    milliseconds instead of waiting 10 real minutes."""

    class FakeClock:
        current = START

        def advance(self, **kwargs):
            self.current = self.current + timedelta(**kwargs)

    fake = FakeClock()

    class FakeDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return fake.current if tz else fake.current.replace(tzinfo=None)

    monkeypatch.setattr(om_module, "datetime", FakeDatetime)
    monkeypatch.setattr(models_module, "datetime", FakeDatetime)
    return fake


def make_user(netid, name):
    user = User(netid=netid, email=f"{netid}@utdallas.edu", full_name=name, is_verified=True)
    user.set_password(PASSWORD)
    db.session.add(user)
    db.session.commit()
    return user.id


def make_listing(seller_id, **fields):
    data = dict(
        title="Software Engineering",
        author="Sommerville",
        edition="10th",
        isbn="9780133943030",
        course_code="CS 3354",
        condition="Good",
        price_cents=2500,
        status=ListingStatus.AVAILABLE.value,
    )
    data.update(fields)
    listing = Listing(seller_id=seller_id, **data)
    db.session.add(listing)
    db.session.commit()
    return listing.id


@pytest.fixture
def people(app):
    seller = make_user("sel230001", "Sam Seller")
    buyer = make_user("buy230002", "Bea Buyer")
    other = make_user("oth230003", "Oli Other")
    listing = make_listing(seller)
    return SimpleNamespace(seller=seller, buyer=buyer, other=other, listing=listing)


def listing_status(listing_id):
    db.session.expire_all()
    return db.session.get(Listing, listing_id).status


def order_for(listing_id):
    db.session.expire_all()
    return Order.query.filter_by(listing_id=listing_id).first()


def fake_stripe_session(order, buyer_id, **overrides):
    data = dict(
        id="cs_test_fake",
        metadata=SimpleNamespace(
            to_dict=lambda: {"order_id": str(order.id), "buyer_id": str(buyer_id)}
        ),
        amount_total=order.amount_cents,
        currency="usd",
        livemode=False,
        payment_status="paid",
        payment_intent="pi_test_fake",
    )
    data.update(overrides)
    return SimpleNamespace(**data)


# ------------------------------------------------------ reserve and hold

# T-R1 · Oracle: UC-03 step (2) and postcondition; FR-10.
# Reserving an Available listing places a hold for this buyer, and the
# listing no longer shows as Available to other buyers.
def test_reserve_available_listing_creates_hold(people):
    body, status = create_hold(people.listing, people.buyer)

    assert status == 201
    order = order_for(people.listing)
    assert order.buyer_id == people.buyer
    assert order.status == OrderStatus.PENDING_PAYMENT.value
    assert listing_status(people.listing) != ListingStatus.AVAILABLE.value


# T-R2 · Oracle: FR-08 (hold lasts 10 minutes from selecting Reserve).
# Guards against defect D1 (hold length was configured as 30 minutes).
def test_hold_length_is_ten_minutes(people, clock):
    assert TestingConfig.RESERVATION_HOLD_MINUTES == 10

    create_hold(people.listing, people.buyer)

    order = order_for(people.listing)
    reserved_until = order.reserved_until.replace(tzinfo=timezone.utc)
    assert reserved_until - START == timedelta(minutes=10)


# T-R3 · Oracle: FR-08 and UC-03 alternate flow A2.
# At 9:59 the hold is still active, so a second buyer is turned away.
def test_hold_still_active_at_9_59(people, clock):
    create_hold(people.listing, people.buyer)
    clock.advance(minutes=9, seconds=59)

    body, status = create_hold(people.listing, people.other)

    assert status == 409
    assert order_for(people.listing).buyer_id == people.buyer


# T-R4 · Oracle: FR-08 and UC-03 alternate flow A4.
# At 10:01 with no payment, the hold has ended and the listing can be
# reserved by someone else.
def test_hold_released_at_10_01(people, clock):
    create_hold(people.listing, people.buyer)
    clock.advance(minutes=10, seconds=1)

    body, status = create_hold(people.listing, people.other)

    assert status == 201
    assert order_for(people.listing).buyer_id == people.other


# T-R5 · Oracle: FR-08 acceptance criterion ("after 10 minutes the
# listing is Available again") and FR-10 (Available listings appear in
# search). Expected to FAIL: defect D4. Expired holds are only released
# when someone tries to reserve or pay, so search keeps hiding the book.
@pytest.mark.xfail(strict=True, reason="Defect D4: expired hold not released for search")
def test_expired_hold_listing_reappears_in_search(app, people, clock):
    create_hold(people.listing, people.buyer)
    clock.advance(minutes=10, seconds=1)

    page = app.test_client().get("/?q=Software")

    assert b"Software Engineering" in page.data


# T-R6 · Oracle: UC-03 alternate flow A1.
def test_seller_cannot_reserve_own_listing(people):
    body, status = create_hold(people.listing, people.seller)

    assert status == 400
    assert order_for(people.listing) is None
    assert listing_status(people.listing) == ListingStatus.AVAILABLE.value


# T-R7 · Oracle: UC-03 alternate flow A3 (buyer decides not to pay:
# hold released, listing Available again).
def test_cancel_hold_makes_listing_available(people):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)

    body, status = cancel_hold(order.id, people.buyer)

    assert status == 200
    assert listing_status(people.listing) == ListingStatus.AVAILABLE.value


# T-R9 · Oracle: UC-03 alternate flow A3 (only the Buyer who holds the
# listing decides not to pay). Another student cannot cancel the hold.
# Added after mutation testing showed this check was untested.
def test_other_student_cannot_cancel_hold(people):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)

    body, status = cancel_hold(order.id, people.other)

    assert status == 404
    assert order_for(people.listing).status == OrderStatus.PENDING_PAYMENT.value
    assert listing_status(people.listing) != ListingStatus.AVAILABLE.value


# T-R8 · Oracle: QR-05 (20 buyers reserve the same Available listing at
# the same moment; exactly one succeeds, in 100% of runs, 50 runs).
def test_twenty_simultaneous_buyers_exactly_one_wins(tmp_path, monkeypatch):
    monkeypatch.setattr(
        TestingConfig, "SQLALCHEMY_DATABASE_URI", f"sqlite:///{tmp_path / 'qr05.db'}"
    )
    app = create_app("testing")
    runs, buyers_per_run = 50, 20

    with app.app_context():
        seller = make_user("sel230001", "Sam Seller")
        buyers = [make_user(f"buy{230100 + i}", f"Buyer {i}") for i in range(buyers_per_run)]
        listings = [make_listing(seller, title=f"Book {r}") for r in range(runs)]

    bad_runs = []
    crashed = 0
    for listing_id in listings:
        barrier = threading.Barrier(buyers_per_run)
        results = []
        lock = threading.Lock()

        def attempt(buyer_id):
            with app.app_context():
                barrier.wait()
                try:
                    _, status = create_hold(listing_id, buyer_id)
                except Exception:  # a crash still counts as "did not reserve"
                    status = "crash"
                    db.session.rollback()
                finally:
                    db.session.remove()
                with lock:
                    results.append(status)

        threads = [threading.Thread(target=attempt, args=(b,)) for b in buyers]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        with app.app_context():
            orders = Order.query.filter_by(listing_id=listing_id).count()
        crashed += results.count("crash")
        if results.count(201) != 1 or orders != 1:
            bad_runs.append((listing_id, results.count(201), orders))

    print(f"\nQR-05: {runs} runs x {buyers_per_run} buyers, "
          f"{len(bad_runs)} runs without exactly one winner, "
          f"{crashed} losing requests crashed instead of a 409")
    assert bad_runs == []

    with app.app_context():
        db.drop_all()
        db.engine.dispose()


# ------------------------------------------------------------- payment

# T-P1 · Oracle: FR-06 and UC-03 step (6). A successful payment makes the
# listing Reserved under that buyer, and the buyer sees the title, price
# paid, seller's name and seller's UTD email.
def test_successful_payment_reserves_and_shows_seller_email(people):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)

    body, status = handle_payment_result(order.id, "Succeeded")

    assert status == 200
    assert order_for(people.listing).status == OrderStatus.PAID_ESCROW.value
    assert listing_status(people.listing) == ListingStatus.RESERVED.value
    assert body["seller_email"] == "sel230001@utdallas.edu"
    assert body["seller_name"] == "Sam Seller"
    assert body["amount_cents"] == 2500
    assert body["title"] == "Software Engineering"


# T-P2 · Oracle: UC-03 alternate flow A5. A declined payment keeps the
# hold for the time left and the listing is not given to anyone else.
def test_declined_payment_keeps_hold(people, clock):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)
    hold_end = order.reserved_until
    clock.advance(minutes=3)

    body, status = handle_payment_result(order.id, "Declined")

    after = order_for(people.listing)
    assert status == 402
    assert after.status == OrderStatus.PENDING_PAYMENT.value
    assert after.reserved_until == hold_end
    _, other_status = create_hold(people.listing, people.other)
    assert other_status == 409


# T-P3 · Oracle: UC-03 alternate flow A5 ("rejoins at step 3"): after a
# decline the buyer can pay again within the hold and succeed.
def test_retry_after_decline_succeeds(people, clock):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)
    handle_payment_result(order.id, "Declined")
    clock.advance(minutes=2)

    body, status = handle_payment_result(order.id, "Succeeded")

    assert status == 200
    assert order_for(people.listing).status == OrderStatus.PAID_ESCROW.value


# T-P4 · Oracle: FR-08 and UC-03 alternate flow A4. A payment reported
# after the 10-minute hold has ended does not reserve the listing.
def test_payment_after_hold_expired_is_refused(people, clock):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)
    clock.advance(minutes=10, seconds=1)

    body, status = handle_payment_result(order.id, "Succeeded")

    assert status == 409
    assert order_for(people.listing).status == OrderStatus.EXPIRED.value
    assert listing_status(people.listing) == ListingStatus.AVAILABLE.value


# T-P5 · Oracle: FR-06 and UC-03 step (4) (the processor is asked for
# the amount due). A Stripe session whose amount does not match the
# listing price must not reserve the listing.
def test_stripe_amount_mismatch_does_not_reserve(people, monkeypatch):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)
    order.checkout_session_id = "cs_test_fake"
    db.session.commit()
    monkeypatch.setattr(
        stripe.checkout.Session, "retrieve",
        lambda _id: fake_stripe_session(order, people.buyer, amount_total=100),
    )

    body, status = verify_payment(order.id, people.buyer, "cs_test_fake")

    assert status == 400
    assert order_for(people.listing).status == OrderStatus.PENDING_PAYMENT.value


# T-P6 · Oracle: FR-06. Stripe reports the session as paid with the
# right amount, so the listing becomes Reserved under that buyer.
def test_stripe_paid_session_reserves(people, monkeypatch):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)
    order.checkout_session_id = "cs_test_fake"
    db.session.commit()
    monkeypatch.setattr(
        stripe.checkout.Session, "retrieve",
        lambda _id: fake_stripe_session(order, people.buyer),
    )

    body, status = verify_payment(order.id, people.buyer, "cs_test_fake")

    assert status == 200
    assert order_for(people.listing).status == OrderStatus.PAID_ESCROW.value
    assert order_for(people.listing).buyer_id == people.buyer


# ------------------------------------------------------------- handoff

def paid_order_with_handoff(people):
    create_hold(people.listing, people.buyer)
    order = order_for(people.listing)
    handle_payment_result(order.id, "Succeeded")
    handoff = CampusHandoff(
        order_id=order.id,
        campus_location="Student Union (SU) Info Desk",
        scheduled_time=START,
    )
    db.session.add(handoff)
    db.session.commit()
    return handoff


# T-H1 · Oracle: FR-07 acceptance criterion and UC-04 step (4): only the
# seller has confirmed, so the listing stays Reserved.
def test_seller_confirm_only_stays_reserved(people):
    handoff = paid_order_with_handoff(people)

    handoff.confirm_by_user(people.seller)
    db.session.commit()

    assert listing_status(people.listing) == ListingStatus.RESERVED.value


# T-H2 · Oracle: FR-07 (Sold only after BOTH confirm): buyer alone is not enough.
def test_buyer_confirm_only_stays_reserved(people):
    handoff = paid_order_with_handoff(people)

    handoff.confirm_by_user(people.buyer)
    db.session.commit()

    assert listing_status(people.listing) == ListingStatus.RESERVED.value


# T-H3 · Oracle: FR-07 and UC-04 alternate flow A4: once both have
# confirmed, the listing is Sold and no longer in search (FR-10).
def test_both_confirm_makes_sold(app, people):
    handoff = paid_order_with_handoff(people)

    handoff.confirm_by_user(people.seller)
    handoff.confirm_by_user(people.buyer)
    db.session.commit()

    assert listing_status(people.listing) == ListingStatus.SOLD.value
    page = app.test_client().get("/?q=Software")
    assert b"Software Engineering" not in page.data


# T-H4 · Oracle: FR-07 ("the buyer and the seller"): a third student's
# confirmation does not count toward Sold.
def test_stranger_confirm_does_not_count(people):
    handoff = paid_order_with_handoff(people)

    handoff.confirm_by_user(people.seller)
    handoff.confirm_by_user(people.other)
    db.session.commit()

    assert listing_status(people.listing) == ListingStatus.RESERVED.value


# --------------------------------------------------------- buyer pages

# T-U1 · Oracle: UC-02 (signed-in buyer sees matching Available listings)
# and UC-03 step (0) (the system shows the listing the buyer opened).
# Found defect D6: the pages link to an 'orders.reserve' route that does
# not exist, so both pages crash for a signed-in buyer.
def test_signed_in_buyer_can_open_search_and_listing(app, people):
    client = app.test_client()
    client.post("/auth/login", data={"identifier": "buy230002", "password": PASSWORD})
    app.config["PROPAGATE_EXCEPTIONS"] = False

    search = client.get("/?q=Software")
    detail = client.get(f"/listings/{people.listing}")

    assert search.status_code == 200
    assert b"Software Engineering" in search.data
    assert detail.status_code == 200


# ------------------------------------------------------------ card data

# T-S1 · Oracle: QR-03 and CON-02 (no card number stored in the
# BookBridge database). No table has a column that could hold card data.
def test_no_card_columns_in_schema(app):
    suspicious = ("card", "pan", "cvc", "cvv", "expiry", "exp_month", "exp_year")
    columns = [
        f"{table}.{col['name']}"
        for table in inspect(db.engine).get_table_names()
        for col in inspect(db.engine).get_columns(table)
    ]

    flagged = [c for c in columns if any(word in c.split(".")[1].lower() for word in suspicious)]

    assert columns, "schema inspection found no columns at all"
    assert flagged == []
