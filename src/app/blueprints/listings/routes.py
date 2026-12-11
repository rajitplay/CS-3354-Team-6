import re
from decimal import Decimal, InvalidOperation

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from ...extensions import db
from ...models import BookCondition, Listing, ListingStatus

listings_bp = Blueprint("listings", __name__)

ISBN_CLEAN_PATTERN = re.compile(r"[^0-9Xx]")
VALID_CONDITIONS = [c.value for c in BookCondition]


def _normalize_isbn(raw_isbn: str) -> str:
    """Strip hyphens/spaces and uppercase any trailing 'X'."""
    return ISBN_CLEAN_PATTERN.sub("", raw_isbn).upper()


def _parse_price_cents(raw_price: str) -> int | None:
    """Convert dollar string (e.g., '25.50') to integer cents safely."""
    try:
        dollars = Decimal(raw_price.strip())
    except (InvalidOperation, AttributeError):
        return None
    if dollars < 0 or dollars > Decimal("9999.99"):
        return None
    return int((dollars * 100).quantize(Decimal("1")))


@listings_bp.route("/")
def index():
    """Browse and search all available textbooks."""
    q = request.args.get("q", "").strip()
    condition_filter = request.args.get("condition", "").strip()
    sort = request.args.get("sort", "newest").strip()

    query = Listing.query.filter_by(status=ListingStatus.AVAILABLE.value)

    if q:
        clean_q_isbn = _normalize_isbn(q)
        like_term = f"%{q}%"
        filters = [
            Listing.title.ilike(like_term),
            Listing.author.ilike(like_term),
            Listing.course_code.ilike(like_term),
        ]
        if clean_q_isbn:
            filters.append(Listing.isbn.ilike(f"%{clean_q_isbn}%"))
        query = query.filter(or_(*filters))

    if condition_filter in VALID_CONDITIONS:
        query = query.filter(Listing.condition == condition_filter)

    if sort == "price_asc":
        query = query.order_by(Listing.price_cents.asc())
    elif sort == "price_desc":
        query = query.order_by(Listing.price_cents.desc())
    else:
        query = query.order_by(Listing.created_at.desc())

    books = query.all()
    return render_template(
        "listings/index.html",
        books=books,
        search_query=q,
        selected_condition=condition_filter,
        selected_sort=sort,
        conditions=VALID_CONDITIONS,
    )


@listings_bp.route("/listings/<int:listing_id>")
def detail(listing_id: int):
    """View full details for a single textbook listing."""
    book = db.session.get(Listing, listing_id)
    if not book or book.status == ListingStatus.REMOVED.value:
        abort(404)
    return render_template("listings/detail.html", book=book)


@listings_bp.route("/listings/new", methods=["GET", "POST"])
@login_required
def create():
    """Create a new used textbook listing."""
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        edition = request.form.get("edition", "").strip() or None
        raw_isbn = request.form.get("isbn", "")
        course_code = request.form.get("course_code", "").strip().upper() or None
        condition = request.form.get("condition", BookCondition.GOOD.value)
        raw_price = request.form.get("price", "")
        description = request.form.get("description", "").strip() or None

        isbn = _normalize_isbn(raw_isbn)
        price_cents = _parse_price_cents(raw_price)

        # Validation
        errors = []
        if not title or not author:
            errors.append("Book title and author are required.")
        if len(isbn) not in (10, 13):
            errors.append("ISBN must be 10 or 13 characters (hyphens optional).")
        if condition not in VALID_CONDITIONS:
            errors.append("Please select a valid book condition.")
        if price_cents is None:
            errors.append("Please enter a valid price between $0.00 and $9,999.99.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "listings/create.html",
                conditions=VALID_CONDITIONS,
                form_data=request.form,
            )

        listing = Listing(
            seller_id=current_user.id,
            title=title,
            author=author,
            edition=edition,
            isbn=isbn,
            course_code=course_code,
            condition=condition,
            price_cents=price_cents,
            description=description,
            status=ListingStatus.AVAILABLE.value,
        )
        db.session.add(listing)
        db.session.commit()

        flash(f"Listed '{listing.title}' for {listing.formatted_price}!", "success")
        return redirect(url_for("listings.detail", listing_id=listing.id))

    return render_template(
        "listings/create.html",
        conditions=VALID_CONDITIONS,
        form_data={},
    )


@listings_bp.route("/listings/<int:listing_id>/edit", methods=["GET", "POST"])
@login_required
def edit(listing_id: int):
    """Edit an available listing owned by the current user (FR-03)."""
    book = db.session.get(Listing, listing_id)
    if not book or book.status == ListingStatus.REMOVED.value:
        abort(404)

    if book.seller_id != current_user.id:
        flash("You can only edit your own listings.", "danger")
        return redirect(url_for("listings.index"))

    if book.status != ListingStatus.AVAILABLE.value:
        flash("Reserved or sold listings cannot be edited.", "warning")
        return redirect(url_for("listings.my_listings"))

    if request.method == "POST":
        title = request.form.get("title", "").strip()
        author = request.form.get("author", "").strip()
        edition = request.form.get("edition", "").strip() or None
        raw_isbn = request.form.get("isbn", "")
        course_code = request.form.get("course_code", "").strip().upper() or None
        condition = request.form.get("condition", BookCondition.GOOD.value)
        raw_price = request.form.get("price", "")
        description = request.form.get("description", "").strip() or None

        isbn = _normalize_isbn(raw_isbn)
        price_cents = _parse_price_cents(raw_price)

        # Same validation rules as create()
        errors = []
        if not title or not author:
            errors.append("Book title and author are required.")
        if len(isbn) not in (10, 13):
            errors.append("ISBN must be 10 or 13 characters (hyphens optional).")
        if condition not in VALID_CONDITIONS:
            errors.append("Please select a valid book condition.")
        if price_cents is None:
            errors.append("Please enter a valid price between $0.00 and $9,999.99.")

        if errors:
            for err in errors:
                flash(err, "danger")
            return render_template(
                "listings/edit.html",
                book=book,
                conditions=VALID_CONDITIONS,
                form_data=request.form,
            )

        book.title = title
        book.author = author
        book.edition = edition
        book.isbn = isbn
        book.course_code = course_code
        book.condition = condition
        book.price_cents = price_cents
        book.description = description
        db.session.commit()

        flash(f"Updated '{book.title}'.", "success")
        return redirect(url_for("listings.detail", listing_id=book.id))

    # GET: pre-fill the form with the current values
    form_data = {
        "title": book.title,
        "author": book.author,
        "edition": book.edition or "",
        "isbn": book.isbn,
        "course_code": book.course_code or "",
        "condition": book.condition,
        "price": f"{book.price_cents / 100:.2f}",
        "description": book.description or "",
    }
    return render_template(
        "listings/edit.html",
        book=book,
        conditions=VALID_CONDITIONS,
        form_data=form_data,
    )


@listings_bp.route("/my-listings")
@login_required
def my_listings():
    """Dashboard showing the current student's active, reserved, and sold books."""
    books = (
        Listing.query.filter(
            Listing.seller_id == current_user.id,
            Listing.status != ListingStatus.REMOVED.value,
        )
        .order_by(Listing.created_at.desc())
        .all()
    )
    return render_template("listings/my_listings.html", books=books)


@listings_bp.route("/listings/<int:listing_id>/remove", methods=["POST"])
@login_required
def remove(listing_id: int):
    """Soft-delete an available listing owned by the current user."""
    book = db.session.get(Listing, listing_id)
    if not book:
        abort(404)

    if book.seller_id != current_user.id:
        flash("You can only remove your own listings.", "danger")
        return redirect(url_for("listings.index"))

    if book.status != ListingStatus.AVAILABLE.value:
        flash("Reserved or sold listings cannot be removed.", "warning")
        return redirect(url_for("listings.my_listings"))

    book.status = ListingStatus.REMOVED.value
    db.session.commit()
    flash(f"Removed '{book.title}' from BookBridge.", "info")
    return redirect(url_for("listings.my_listings"))
