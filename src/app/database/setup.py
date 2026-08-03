"""Database lifecycle helpers: schema creation, seeding, teardown.

Queries live on the models themselves (e.g. ``User.get_all_users()``), not here.
"""

from app.database import db


def init_db(app):
    """Create any tables that don't exist yet."""
    with app.app_context():
        import app.models  # noqa: F401 — registers models before create_all

        db.create_all()


def seed_db(app):
    """Insert a few sample users. Skips seeding if the table isn't empty."""
    from app.models import User

    with app.app_context():
        if User.query.first() is not None:
            return

        for name, email in [
            ("Alice", "alice@example.com"),
            ("Bob", "bob@example.com"),
            ("Carol", "carol@example.com"),
        ]:
            User.create_user(name, email)


def reset_db(app):
    """Drop every table and recreate the schema. Destroys all data."""
    with app.app_context():
        import app.models  # noqa: F401

        db.drop_all()
        db.create_all()
