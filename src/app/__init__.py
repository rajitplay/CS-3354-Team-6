import os
from flask import Flask

from .config import config_by_name
from .extensions import db, login_manager


def create_app(config_name: str | None = None) -> Flask:
    env = config_name or os.environ.get("FLASK_ENV", "development")
    app = Flask(__name__)
    app.config.from_object(config_by_name[env])

    db.init_app(app)
    login_manager.init_app(app)

    from .blueprints.auth.routes import auth_bp
    from .blueprints.listings.routes import listings_bp
    from .blueprints.orders.routes import orders_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(listings_bp)
    app.register_blueprint(orders_bp)

    with app.app_context():
        db.create_all()

    return app
