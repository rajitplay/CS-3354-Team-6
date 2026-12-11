import re
from urllib.parse import urljoin, urlparse

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ...extensions import db
from ...models import User

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

# Standard UTD NetID format (e.g., abc123456)
NETID_PATTERN = re.compile(r"^[a-z]{2,3}\d{6}$")


def _is_safe_redirect_url(target: str | None) -> bool:
    """Prevent open-redirect vulnerabilities on the ?next= parameter."""
    if not target:
        return False
    ref_url = urlparse(request.host_url)
    test_url = urlparse(urljoin(request.host_url, target))
    return test_url.scheme in ("http", "https") and ref_url.netloc == test_url.netloc


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("listings.index"))

    if request.method == "POST":
        full_name = request.form.get("full_name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        allowed_domain = current_app.config["ALLOWED_EMAIL_DOMAIN"].lower()

        # 1. Validate required fields
        if not full_name or not email or not password:
            flash("All fields are required.", "danger")
            return render_template("auth/register.html", full_name=full_name, email=email)

        # 2. Enforce @utdallas.edu domain
        if not email.endswith(allowed_domain):
            flash(f"Registration is restricted to {allowed_domain} email addresses.", "danger")
            return render_template("auth/register.html", full_name=full_name, email=email)

        netid = email.split("@", 1)[0]
        if not NETID_PATTERN.match(netid):
            flash("Please use your standard UTD NetID email (e.g., abc123456@utdallas.edu).", "warning")
            return render_template("auth/register.html", full_name=full_name, email=email)

        # 3. Validate password
        if len(password) < 8:
            flash("Password must be at least 8 characters long.", "danger")
            return render_template("auth/register.html", full_name=full_name, email=email)

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("auth/register.html", full_name=full_name, email=email)

        # 4. Prevent duplicate email or NetID
        existing_user = User.query.filter(
            (User.email == email) | (User.netid == netid)
        ).first()
        if existing_user:
            flash("An account with this UTD NetID or email already exists. Please log in.", "warning")
            return redirect(url_for("auth.login"))

        # 5. Create and persist user
        user = User(
            netid=netid,
            email=email,
            full_name=full_name,
            is_verified=True,  # Set to False if adding email OTP verification later
        )
        user.set_password(password)

        db.session.add(user)
        db.session.commit()

        login_user(user)
        flash(f"Welcome to BookBridge, {user.full_name} ({user.netid})!", "success")
        return redirect(url_for("listings.index"))

    return render_template("auth/register.html")


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("listings.index"))

    if request.method == "POST":
        identifier = request.form.get("identifier", "").strip().lower()
        password = request.form.get("password", "")
        remember = bool(request.form.get("remember"))

        # Allow login with either full @utdallas.edu email or bare NetID
        if "@" in identifier:
            user = User.query.filter_by(email=identifier).first()
        else:
            user = User.query.filter_by(netid=identifier).first()

        if user and user.check_password(password):
            login_user(user, remember=remember)
            flash(f"Signed in as {user.netid}.", "success")

            next_page = request.args.get("next")
            if _is_safe_redirect_url(next_page):
                return redirect(next_page)
            return redirect(url_for("listings.index"))

        flash("Invalid UTD NetID/email or password.", "danger")
        return render_template("auth/login.html", identifier=identifier)

    return render_template("auth/login.html")


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    logout_user()
    flash("You have been logged out of BookBridge.", "info")
    return redirect(url_for("auth.login"))
