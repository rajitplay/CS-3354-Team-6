import stripe

from flask import current_app
from ..extensions import db
from ..models import Order, OrderStatus


def create_checkout_session(order_id, buyer_id, success_url, cancel_url):
    order = db.session.get(Order, order_id)

    if not order or order.buyer_id != buyer_id:
        return {"error": "Order not found"}, 404

    if order.status != OrderStatus.PENDING_PAYMENT.value:
        return {"error": "Order is not awaiting payment"}, 409

    if order.is_reservation_expired:
        return {"error": "Reservation has expired"}, 409

    if order.amount_cents <= 0:
        return {"error": "Invalid payment amount"}, 400

    secret_key = current_app.config.get("STRIPE_SECRET_KEY")

    if not secret_key or not secret_key.startswith("sk_test_"):
        return {"error": "Stripe sandbox is not configured"}, 503

    stripe.api_key = secret_key

    try:
        if order.checkout_session_id:
            session = stripe.checkout.Session.retrieve(
                order.checkout_session_id
            )

            if session.status == "open":
                return {
                    "checkout_url": session.url,
                    "session_id": session.id,
                }, 200

            return {"error": "Checkout session already closed"}, 409

        session = stripe.checkout.Session.create(
            mode="payment",
            line_items=[
                {
                    "price_data": {
                        "currency": "usd",
                        "product_data": {
                            "name": order.listing.title,
                        },
                        "unit_amount": order.amount_cents,
                    },
                    "quantity": 1,
                }
            ],
            metadata={
                "order_id": str(order.id),
                "buyer_id": str(order.buyer_id),
            },
            success_url=success_url,
            cancel_url=cancel_url,
            idempotency_key=f"bookbridge-{order.id}-{order.created_at.isoformat()}",
        )

        order.checkout_session_id = session.id
        db.session.commit()

        return {
            "checkout_url": session.url,
            "session_id": session.id,
        }, 200

    except stripe.StripeError:
        db.session.rollback()
        return {"error": "Unable to start Stripe Checkout"}, 502
def verify_payment(order_id, buyer_id, session_id):
    from ..order_manager import handle_payment_result

    order = db.session.get(Order, order_id)

    if not order or order.buyer_id != buyer_id:
        return {"error": "Order not found"}, 404

    if not session_id or order.checkout_session_id != session_id:
        return {"error": "Invalid checkout session"}, 400

    secret_key = current_app.config.get("STRIPE_SECRET_KEY")

    if not secret_key or not secret_key.startswith("sk_test_"):
        return {"error": "Stripe sandbox is not configured"}, 503

    stripe.api_key = secret_key

    try:
        session = stripe.checkout.Session.retrieve(session_id)

        if session.metadata.to_dict().get("order_id") != str(order.id):
            return {"error": "Order verification failed"}, 400

        if session.metadata.to_dict().get("buyer_id") != str(buyer_id):
            return {"error": "Buyer verification failed"}, 400

        if session.amount_total != order.amount_cents:
            return {"error": "Payment amount mismatch"}, 400

        if session.currency != "usd" or session.livemode:
            return {"error": "Invalid payment configuration"}, 400

        if session.payment_status != "paid":
            return {"error": "Payment not completed"}, 402

        if order.status in (
            OrderStatus.PAID_ESCROW.value,
            OrderStatus.COMPLETED.value,
        ):
            return {
                "status": order.status,
                "order_id": order.id,
                "title": order.listing.title,
                "amount_cents": order.amount_cents,
                "seller_name": order.listing.seller.full_name,
                "seller_email": order.listing.seller.email,
            }, 200

        if (
            order.is_reservation_expired
            or order.status != OrderStatus.PENDING_PAYMENT.value
        ):
            return {
                "error": "Payment received after hold ended",
                "requires_reconciliation": True,
            }, 409

        return handle_payment_result(
            order_id=order.id,
            result="Succeeded",
            checkout_session_id=session.id,
            payment_intent_id=session.payment_intent,
        )

    except stripe.StripeError:
        db.session.rollback()
        return {"error": "Unable to verify Stripe payment"}, 502


def cancel_checkout(order_id, buyer_id):
    from ..order_manager import cancel_hold

    order = db.session.get(Order, order_id)

    if not order or order.buyer_id != buyer_id:
        return {"error": "Order not found"}, 404

    if order.status != "pending_payment":
        return {"error": "Only active holds can be cancelled"}, 400

    if order.checkout_session_id:
        secret = current_app.config["STRIPE_SECRET_KEY"]

        if not secret.startswith("sk_test_"):
            return {"error": "Stripe sandbox required"}, 503

        stripe.api_key = secret

        try:
            session = stripe.checkout.Session.retrieve(
                order.checkout_session_id
            )

            if session.payment_status == "paid":
                return {"error": "Payment already completed"}, 409

            if session.status == "open":
                session = stripe.checkout.Session.expire(session.id)

            if session.status != "expired":
                return {"error": "Checkout cannot be cancelled"}, 409

        except stripe.StripeError:
            return {"error": "Unable to cancel Stripe Checkout"}, 502

    return cancel_hold(order_id, buyer_id)
