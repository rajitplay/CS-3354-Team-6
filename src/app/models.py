from datetime import datetime, timezone
from enum import Enum

from flask_login import UserMixin
from sqlalchemy import CheckConstraint
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager


class BookCondition(str, Enum):
    NEW = "New"
    LIKE_NEW = "Like New"
    GOOD = "Good"
    FAIR = "Fair"
    POOR = "Poor"


class ListingStatus(str, Enum):
    AVAILABLE = "available"
    RESERVED = "reserved"
    SOLD = "sold"
    REMOVED = "removed"


class OrderStatus(str, Enum):
    PENDING_PAYMENT = "pending_payment"
    PAID_ESCROW = "paid_escrow"
    COMPLETED = "completed"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


class User(UserMixin, db.Model):
    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    netid = db.Column(db.String(20), unique=True, nullable=False, index=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    full_name = db.Column(db.String(100), nullable=False)
    password_hash = db.Column(db.String(256), nullable=False)
    is_verified = db.Column(db.Boolean, default=False, nullable=False)
    created_at = db.Column(
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    listings = db.relationship(
        "Listing", back_populates="seller", lazy="dynamic", cascade="all, delete-orphan"
    )
    purchases = db.relationship("Order", back_populates="buyer", lazy="dynamic")

    def set_password(self, raw_password: str) -> None:
        self.password_hash = generate_password_hash(raw_password)

    def check_password(self, raw_password: str) -> bool:
        return check_password_hash(self.password_hash, raw_password)

    def __repr__(self) -> str:
        return f"<User {self.netid}>"


@login_manager.user_loader
def load_user(user_id: str) -> User | None:
    return db.session.get(User, int(user_id))


class Listing(db.Model):
    __tablename__ = "listings"
    __table_args__ = 
  (
        CheckConstraint("price_cents >= 0", name="ck_listing_price_non_negative"),
  )

    id = db.Column(db.Integer, primary_key=True)
    seller_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    title = db.Column(db.String(200), nullable=False, index=True)
    author = db.Column(db.String(150), nullable=False)
    edition = db.Column(db.String(30), nullable=True)
    isbn = db.Column(db.String(13), nullable=False, index=True)
    course_code = db.Column(db.String(20), nullable=True, index=True)  # e.g., "CS 3345"
    condition = db.Column(db.String(20), default=BookCondition.GOOD.value, nullable=False)
    description = db.Column(db.Text, nullable=True)

    # Store price in integer cents for exact compatibility with Stripe
    price_cents = db.Column(db.Integer, nullable=False)
    status = db.Column
    (
        db.String(20), default=ListingStatus.AVAILABLE.value, nullable=False, index=True
    )

    created_at = db.Column
    (
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    updated_at = db.Column
    (
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    seller = db.relationship("User", back_populates="listings")
    order = db.relationship("Order", back_populates="listing", uselist=False)

    @property
    def price_dollars(self) -> float:
        return self.price_cents / 100.0

    @property
    def formatted_price(self) -> str:
        return f"${self.price_cents / 100:.2f}"

    def __repr__(self) -> str:
        return f"<Listing {self.id}: {self.title} ({self.formatted_price})>"


class Order(db.Model):
    __tablename__ = "orders"

    id = db.Column(db.Integer, primary_key=True)
    listing_id = db.Column
    (
        db.Integer, db.ForeignKey("listings.id"), unique=True, nullable=False
    )
    buyer_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)

    amount_cents = db.Column(db.Integer, nullable=False)
    status = db.Column
    (
        db.String(25), default=OrderStatus.PENDING_PAYMENT.value, nullable=False, index=True
    )

    # Third-party payment provider tracking (Stripe Checkout / PaymentIntent)
    payment_provider = db.Column(db.String(30), default="stripe", nullable=False)
    checkout_session_id = db.Column(db.String(120), unique=True, nullable=True, index=True)
    payment_intent_id = db.Column(db.String(120), unique=True, nullable=True)

    reserved_until = db.Column(db.DateTime(timezone=True), nullable=True)
    paid_at = db.Column(db.DateTime(timezone=True), nullable=True)
    created_at = db.Column
    (
        db.DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    listing = db.relationship("Listing", back_populates="order")
    buyer = db.relationship("User", back_populates="purchases")
    handoff = db.relationship
    (
        "CampusHandoff", back_populates="order", uselist=False, cascade="all, delete-orphan"
    )

    @property
    def is_reservation_expired(self) -> bool:
        if self.status != OrderStatus.PENDING_PAYMENT.value or not self.reserved_until:
            return False
        expiry = 
        (
            self.reserved_until.replace(tzinfo=timezone.utc)
            if self.reserved_until.tzinfo is None
            else self.reserved_until
        )
        return datetime.now(timezone.utc) > expiry

    def __repr__(self) -> str:
        return f"<Order {self.id} [{self.status}]>"


class CampusHandoff(db.Model):
    __tablename__ = "campus_handoffs"

    id = db.Column(db.Integer, primary_key=True)
    order_id = db.Column
    (
        db.Integer, db.ForeignKey("orders.id"), unique=True, nullable=False
    )

    campus_location = db.Column(db.String(120), nullable=False)
    scheduled_time = db.Column(db.DateTime(timezone=True), nullable=False)
    notes = db.Column(db.Text, nullable=True)

    # Dual confirmation marks the handoff and order as completed
    buyer_confirmed = db.Column(db.Boolean, default=False, nullable=False)
    seller_confirmed = db.Column(db.Boolean, default=False, nullable=False)
    completed_at = db.Column(db.DateTime(timezone=True), nullable=True)

    order = db.relationship("Order", back_populates="handoff")

    def confirm_by_user(self, user_id: int) -> None:
        if user_id == self.order.buyer_id:
            self.buyer_confirmed = True
        elif user_id == self.order.listing.seller_id:
            self.seller_confirmed = True

        if self.buyer_confirmed and self.seller_confirmed:
            self.completed_at = datetime.now(timezone.utc)
            self.order.status = OrderStatus.COMPLETED.value
            self.order.listing.status = ListingStatus.SOLD.value

    def __repr__(self) -> str:
        return f"<CampusHandoff Order={self.order_id} @ {self.campus_location}>"
