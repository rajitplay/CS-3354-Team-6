from app import create_app
from app.extensions import db
from app.models import User, Listing, Order
from app.order_manager import create_hold
from app.services.payment import create_checkout_session

app = create_app("testing")

with app.app_context():
    seller = User(
        netid="testseller",
        email="testseller@utdallas.edu",
        full_name="Test Seller",
        is_verified=True
    )
    seller.set_password("TestPassword123")

    buyer = User(
        netid="testbuyer",
        email="testbuyer@utdallas.edu",
        full_name="Test Buyer",
        is_verified=True
    )
    buyer.set_password("TestPassword123")

    db.session.add_all([seller, buyer])
    db.session.commit()

    listing = Listing(
        seller_id=seller.id,
        title="Calculus Textbook",
        author="Test Author",
        edition="1",
        isbn="9780134685991",
        course_code="MATH2413",
        condition="Good",
        description="Sandbox payment test",
        price_cents=2500,
        status="available"
    )

    db.session.add(listing)
    db.session.commit()

    result = create_hold(listing.id, buyer.id)
    print("Reservation result:", result)

    order = Order.query.filter_by(
        listing_id=listing.id
    ).first()

    if order:
        result, status = create_checkout_session(
            order.id,
            buyer.id,
            "https://example.com/success?session_id={CHECKOUT_SESSION_ID}",
            "https://example.com/cancel"
        )

        print("Checkout status:", status)
        print("Checkout URL generated:", bool(result.get("checkout_url")))

        if status != 200:
            print("Checkout error:", result)

        if status == 200:
            from app.services.payment import verify_payment

            print("\nOpen this Checkout URL in your browser:")
            print(result["checkout_url"])

            input("\nComplete the test payment, then press Enter: ")

            verified, code = verify_payment(
                order.id,
                buyer.id,
                result["session_id"]
            )

            db.session.refresh(order)
            db.session.refresh(listing)

            print("Verification status:", code)
            print("Verification result:", verified)
            print("Final order status:", order.status)
            print("Final listing status:", listing.status)

            if code == 200:
                duplicate, duplicate_code = verify_payment(
                    order.id,
                    buyer.id,
                    result["session_id"]
                )

                print("Duplicate verification status:", duplicate_code)
                print("Duplicate verification result:", duplicate)
                print("Total orders:", Order.query.count())
                print("Final order status:", order.status)
