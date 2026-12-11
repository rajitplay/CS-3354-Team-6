import os
from datetime import timedelta
from pathlib import Path
from dotenv import load_dotenv

# Resolve repository root so .env is found whether running from repo root or src/
BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent
load_dotenv(REPO_ROOT / ".env")


class Config:
    """Base configuration shared across environments."""
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-bookbridge-change-in-prod")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # UTD-specific domain & campus defaults
    ALLOWED_EMAIL_DOMAIN = "@utdallas.edu"
    CAMPUS_MEETUP_SPOTS = (
        "Eugene McDermott Library (MC) Lobby",
        "Student Union (SU) Info Desk",
        "Engineering and Computer Science West (ECSW) Atrium",
        "Naveen Jindal School of Management (JSOM) Commons",
        "Activity Center (AB) Entrance",
    )

    # Reservation & Payment settings (Stripe sandbox / production)
    RESERVATION_HOLD_MINUTES = int(os.environ.get("RESERVATION_HOLD_MINUTES", 10))
    STRIPE_SECRET_KEY = os.environ.get("STRIPE_SECRET_KEY", "")
    STRIPE_PUBLISHABLE_KEY = os.environ.get("STRIPE_PUBLISHABLE_KEY", "")
    STRIPE_WEBHOOK_SECRET = os.environ.get("STRIPE_WEBHOOK_SECRET", "")

    # Session security
    REMEMBER_COOKIE_DURATION = timedelta(days=7)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"


class DevelopmentConfig(Config):
    DEBUG = True
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{BASE_DIR / 'bookbridge_dev.db'}"
    )


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = True
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL")


config_by_name = {
    "development": DevelopmentConfig,
    "testing": TestingConfig,
    "production": ProductionConfig,
}
