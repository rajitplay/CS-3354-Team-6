from datetime import datetime, timedelta, timezone
from flask import current_app
from .extensions import db
from .models import Listing, ListingStatus, Order, OrderStatus

DEFAULT_HOLD_MINUTES = 10


def _get_hold_minutes() -> int:
    return int(current_app.config.get("RESERVATION_HOLD_MINUTES", DEFAULT_HOLD_MINUTES))


def release_expired_holds(listing_id=None):
    query = Order.query.filter(
        Order.status == OrderStatus.PENDING_PAYMENT.value,
        Order.reserved_until.isnot(None),
    )
    if listing_id is not None:
        query = query.filter(Order.listing_id == listing_id)

    changed = False
    for order in query.all():
        if order.is_reservation_expired:
            order.status = OrderStatus.EXPIRED.value
            if order.listing and order.listing.status == ListingStatus.RESERVED.value:
                order.listing.status = ListingStatus.AVAILABLE.value
            changed = True

    if changed:
        db.session.commit()

def create_hold(listing_id, buyer_id):
    release_expired_holds(listing_id)
    listing = (
        db.session.query(Listing)
        .filter_by(id=listing_id)
        .with_for_update()
        .first()
    )
    if not listing:
        return {"error": "Listing not found"}, 404
    if listing.seller_id == buyer_id:
        return {"error": "Cannot reserve your own listing"}, 400
    if listing.status != ListingStatus.AVAILABLE.value:
        return {"error": "Listing is no longer available"}, 409

    existing = Order.query.filter_by(listing_id=listing_id).first()
    if existing:
        if existing.status in (
            OrderStatus.PENDING_PAYMENT.value,
            OrderStatus.PAID_ESCROW.value,
            OrderStatus.COMPLETED.value,
        ):
            return {"error": "Listing is currently held or purchased"}, 409
        db.session.delete(existing)
        db.session.flush()

    now = datetime.now(timezone.utc)
    reserved_until = now + timedelta(minutes=_get_hold_minutes())

    order = Order(
        listing_id=listing.id,
        buyer_id=buyer_id,
        amount_cents=listing.price_cents,
        status=OrderStatus.PENDING_PAYMENT.value,
        reserved_until=reserved_until,
    )
    listing.status = ListingStatus.RESERVED.value

    db.session.add(order)
    db.session.commit()

    return {
        "order_id": order.id,
        "listing_id": listing.id,
        "amount_cents": order.amount_cents,
        "status": order.status,
        "reserved_until": reserved_until.isoformat(),
    }, 201

def cancel_hold(order_id, buyer_id):
    order = db.session.get(Order, order_id)
    if not order or order.buyer_id != buyer_id:
        return {"error": "Order not found"}, 404
    if order.status != OrderStatus.PENDING_PAYMENT.value:
        return {"error": "Only active holds can be cancelled"}, 400

    order.status = OrderStatus.CANCELLED.value
    if order.listing:
        order.listing.status = ListingStatus.AVAILABLE.value
    db.session.commit()

    return {"order_id": order.id, "status": order.status}, 200


def handle_payment_result(
    order_id, result, checkout_session_id=None, payment_intent_id=None
):
    release_expired_holds()
    order = db.session.get(Order, order_id)
    if not order:
        return {"error": "Order not found"}, 404
    if order.status != OrderStatus.PENDING_PAYMENT.value:
        return {"error": f"Order is already {order.status}"}, 409

    if checkout_session_id:
        order.checkout_session_id = checkout_session_id
    if payment_intent_id:
        order.payment_intent_id = payment_intent_id

    if result == "Succeeded":
        order.status = OrderStatus.PAID_ESCROW.value
        order.paid_at = datetime.now(timezone.utc)
        order.listing.status = ListingStatus.RESERVED.value
        db.session.commit()

        return {
            "status": order.status,
            "order_id": order.id,
            "title": order.listing.title,
            "amount_cents": order.amount_cents,
            "seller_name": order.listing.seller.full_name,
            "seller_email": order.listing.seller.email,
        }, 200

    db.session.commit()
    return {
        "status": "payment_not_completed",
        "result": result,
        "reserved_until": (
            order.reserved_until.isoformat() if order.reserved_until else None
        ),
    }, 402
