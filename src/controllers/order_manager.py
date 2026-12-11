from datetime import datetime, timedelta
from models import db, Listing, Reservation, Payment, Notice

HOLD_MINUTES = 10

def release_expired_holds(listing_id=None):
    now = datetime.utcnow()
    query = Reservation.query.filter(
        Reservation.state == "Held",
        Reservation.hold_ends_at < now
    )
    if listing_id is not None:
        query = query.filter(Reservation.listing_id == listing_id)

    expired = query.all()
    for res in expired:
        res.state = "Released"
    if expired:
        db.session.commit()

def create_hold(listing_id, buyer_id):
    release_expired_holds(listing_id)

    listing = db.session.query(Listing).filter_by(id=listing_id).with_for_update().first()
    if not listing:
        return {"error": "Listing not found"}, 404
    if listing.seller_id == buyer_id:
        return {"error": "Cannot reserve your own listing"}, 400
    if listing.status != "Available":
        return {"error": "Listing is no longer available"}, 409

    active = Reservation.query.filter(
        Reservation.listing_id == listing_id,
        Reservation.state.in_(["Held", "Paid"])
    ).first()
    if active:
        return {"error": "Listing is currently held by another buyer"}, 409

    now = datetime.utcnow()
    hold_ends = now + timedelta(minutes=HOLD_MINUTES)
    reservation = Reservation(
        listing_id=listing_id,
        buyer_id=buyer_id,
        reserved_at=now,
        hold_ends_at=hold_ends,
        state="Held"
    )
    db.session.add(reservation)
    db.session.commit()

    return {
        "reservation_id": reservation.id,
        "listing_id": listing.id,
        "amount": listing.price,
        "state": reservation.state,
        "hold_ends_at": hold_ends.isoformat() + "Z"
    }, 201

def cancel_hold(reservation_id, buyer_id):
    reservation = Reservation.query.get(reservation_id)
    if not reservation or reservation.buyer_id != buyer_id:
        return {"error": "Reservation not found"}, 404
    if reservation.state != "Held":
        return {"error": "Only active holds can be cancelled"}, 400

    reservation.state = "Released"
    db.session.commit()
    return {"reservation_id": reservation.id, "state": "Released"}, 200

def handle_payment_result(reservation_id, amount, result, stripe_session_id=None):
    release_expired_holds()
    reservation = Reservation.query.get(reservation_id)
    if not reservation:
        return {"error": "Reservation not found"}, 404
    if reservation.state != "Held":
        return {"error": f"Reservation is already {reservation.state}"}, 409

    payment = Payment(
        reservation_id=reservation.id,
        amount=amount,
        result=result,
        stripe_session_id=stripe_session_id
    )
    db.session.add(payment)

    if result == "Succeeded":
        reservation.state = "Paid"
        listing = reservation.listing
        listing.status = "Reserved"

        notice = Notice(
            student_id=listing.seller_id,
            reservation_id=reservation.id,
            message=f"Your listing '{listing.textbook.title}' has been reserved and paid for."
        )
        db.session.add(notice)
        db.session.commit()

        return {
            "status": "Reserved",
            "reservation_id": reservation.id,
            "title": listing.textbook.title,
            "price_paid": amount,
            "seller_name": listing.seller.name,
            "seller_email": listing.seller.utd_email
        }, 200

    db.session.commit()
    return {
        "status": "Payment not completed",
        "result": result,
        "hold_ends_at": reservation.hold_ends_at.isoformat() + "Z"
    }, 402