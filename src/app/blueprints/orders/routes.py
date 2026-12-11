from flask import Blueprint, jsonify, redirect, request, url_for, session, render_template_string
import secrets
from flask_login import login_required, current_user

from ...services.payment import (
    create_checkout_session,
    verify_payment,
)

orders_bp = Blueprint("orders", __name__, url_prefix="/orders")


@orders_bp.route("/<int:order_id>/checkout", methods=["POST"])
@login_required
def checkout(order_id):
    success_url = url_for(
        "orders.payment_success",
        order_id=order_id,
        _external=True,
    ) + "?session_id={CHECKOUT_SESSION_ID}"

    cancel_url = url_for(
        "orders.payment_cancel",
        order_id=order_id,
        _external=True,
    )

    result, status = create_checkout_session(
        order_id,
        current_user.id,
        success_url,
        cancel_url,
    )

    if status == 200:
        return redirect(result["checkout_url"], code=303)

    return jsonify(result), status


@orders_bp.route("/<int:order_id>/success")
@login_required
def payment_success(order_id):
    session_id = request.args.get("session_id")

    result, status = verify_payment(
        order_id,
        current_user.id,
        session_id,
    )

    return jsonify(result), status


@orders_bp.route("/<int:order_id>/cancel", methods=["GET", "POST"])
@login_required
def payment_cancel(order_id):
    from ...services.payment import cancel_checkout

    token_key = f"cancel_token_{current_user.id}_{order_id}"

    if request.method == "GET":
        token = secrets.token_urlsafe(32)
        session[token_key] = token

        return render_template_string("""
            <h2>Cancel reservation?</h2>
            <p>Confirm to release your textbook reservation.</p>
            <form method="post">
                <input type="hidden" name="csrf_token" value="{{ token }}">
                <button type="submit">Confirm Cancellation</button>
            </form>
            <a href="{{ url_for('listings.index') }}">Return to listings</a>
        """, token=token)

    expected = session.pop(token_key, "")
    submitted = request.form.get("csrf_token", "")

    if not expected or not secrets.compare_digest(expected, submitted):
        return jsonify({"error": "Invalid cancellation token"}), 403

    result, status = cancel_checkout(
        order_id,
        current_user.id,
    )

    return jsonify(result), status
