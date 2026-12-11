"""Tests for the listing features: post (FR-02), edit/delete (FR-03),
search (FR-04) and Available-only search results (FR-10).

Every expected result comes from a requirement or a P2 use-case step,
named in the comment above each test.

Run from the repository root:  pytest tests/test_listings.py
"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import pytest

from app import create_app
from app.extensions import db
from app.models import Listing, ListingStatus, User

PASSWORD = "password123"


@pytest.fixture
def app():
    app = create_app("testing")
    yield app
    with app.app_context():
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


def make_user(app, netid, name):
    with app.app_context():
        user = User(netid=netid, email=f"{netid}@utdallas.edu", full_name=name, is_verified=True)
        user.set_password(PASSWORD)
        db.session.add(user)
        db.session.commit()
        return user.id


def make_listing(app, seller_id, **fields):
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
    with app.app_context():
        listing = Listing(seller_id=seller_id, **data)
        db.session.add(listing)
        db.session.commit()
        return listing.id


def get_listing(app, listing_id):
    with app.app_context():
        listing = db.session.get(Listing, listing_id)
        db.session.expunge(listing)
        return listing


def count_listings(app):
    with app.app_context():
        return Listing.query.count()


def login(client, netid):
    client.post("/auth/login", data={"identifier": netid, "password": PASSWORD})


def logout(client):
    client.get("/auth/logout")


VALID_FORM = {
    "course_code": "CS 3345",
    "title": "Data Structures and Algorithms",
    "author": "Weiss",
    "edition": "4th",
    "isbn": "978-0-13-284737-7",
    "condition": "Like New",
    "price": "40.00",
    "description": "",
}


# T-L1 · Oracle: UC-01 step (6) and postcondition, FR-02, FR-10.
# A posted listing is saved under the Seller with status Available
# and appears in buyer search results.
def test_post_listing_is_available_and_searchable(app, client):
    seller = make_user(app, "sgl230000", "Steven Seller")
    login(client, "sgl230000")

    client.post("/listings/new", data=VALID_FORM, follow_redirects=True)

    with app.app_context():
        listing = Listing.query.filter_by(title="Data Structures and Algorithms").first()
        assert listing is not None
        assert listing.seller_id == seller
        assert listing.status == ListingStatus.AVAILABLE.value
        assert listing.course_code == "CS 3345"
        assert listing.price_cents == 4000

    logout(client)
    page = client.get("/?q=CS 3345")
    assert b"Data Structures and Algorithms" in page.data


# T-L2 · Oracle: UC-01 alternate flow A1 (a required item is missing).
# Nothing is posted and the Seller is told what to fix.
def test_post_listing_missing_title_is_rejected(app, client):
    make_user(app, "sgl230000", "Steven Seller")
    login(client, "sgl230000")

    form = dict(VALID_FORM, title="")
    page = client.post("/listings/new", data=form)

    assert count_listings(app) == 0
    assert b"title and author are required" in page.data


# T-L3 · Oracle: UC-01 alternate flow A2 (ISBN is not 10 or 13 digits).
def test_post_listing_bad_isbn_is_rejected(app, client):
    make_user(app, "sgl230000", "Steven Seller")
    login(client, "sgl230000")

    form = dict(VALID_FORM, isbn="12345")
    page = client.post("/listings/new", data=form)

    assert count_listings(app) == 0
    assert b"ISBN must be 10 or 13" in page.data


# T-L4 · Oracle: FR-03 (a seller can edit their listing).
def test_seller_can_edit_own_listing(app, client):
    seller = make_user(app, "sgl230000", "Steven Seller")
    listing_id = make_listing(app, seller)
    login(client, "sgl230000")

    form = dict(VALID_FORM, title="Software Engineering", isbn="9780133943030", price="18.50")
    client.post(f"/listings/{listing_id}/edit", data=form, follow_redirects=True)

    listing = get_listing(app, listing_id)
    assert listing.price_cents == 1850
    assert listing.condition == "Like New"


# T-L5 · Oracle: FR-03 ("edit or delete THEIR listing").
# A different user cannot change someone else's listing.
def test_other_user_cannot_edit_listing(app, client):
    seller = make_user(app, "sgl230000", "Steven Seller")
    make_user(app, "abc123456", "Other Student")
    listing_id = make_listing(app, seller)
    login(client, "abc123456")

    form = dict(VALID_FORM, price="1.00")
    client.post(f"/listings/{listing_id}/edit", data=form)

    listing = get_listing(app, listing_id)
    assert listing.price_cents == 2500


# T-L6 · Oracle: FR-03 (seller can delete) and FR-10 (only Available
# listings in search). A deleted listing no longer shows in search.
def test_seller_can_delete_listing(app, client):
    seller = make_user(app, "sgl230000", "Steven Seller")
    listing_id = make_listing(app, seller, title="Discrete Math")
    login(client, "sgl230000")

    client.post(f"/listings/{listing_id}/remove", follow_redirects=True)

    listing = get_listing(app, listing_id)
    assert listing.status == ListingStatus.REMOVED.value

    logout(client)
    page = client.get("/?q=Discrete")
    assert b"Discrete Math" not in page.data


# T-L7 · Oracle: FR-04 and UC-02 (search by course, title or ISBN).
@pytest.mark.parametrize("query", ["CS 3354", "Software Engineering", "9780133943030"])
def test_search_by_course_title_or_isbn(app, client, query):
    seller = make_user(app, "sgl230000", "Steven Seller")
    make_listing(app, seller)

    page = client.get("/", query_string={"q": query})
    assert b"Software Engineering" in page.data


# T-L8 · Oracle: FR-10 (only Available listings in buyer search results).
def test_search_hides_reserved_and_sold_listings(app, client):
    seller = make_user(app, "sgl230000", "Steven Seller")
    make_listing(app, seller, title="Available Book")
    make_listing(app, seller, title="Reserved Book", status=ListingStatus.RESERVED.value)
    make_listing(app, seller, title="Sold Book", status=ListingStatus.SOLD.value)

    page = client.get("/?q=Book")
    assert b"Available Book" in page.data
    assert b"Reserved Book" not in page.data
    assert b"Sold Book" not in page.data
