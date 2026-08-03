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
    """Insert a few sample users, each with a funded account.

    Skips seeding if the users table isn't empty.
    """
    from app.models import User
    from app.services import open_account

    with app.app_context():
        if User.query.first() is not None:
            return

        for name, email in [
            ("Alice", "alice@example.com"),
            ("Bob", "bob@example.com"),
            ("Carol", "carol@example.com"),
        ]:
            user = User.create_user(name, email)
            open_account(user_id=user.id, name="Checking")


def reset_db(app):
    """Drop every table and recreate the schema. Destroys all data."""
    with app.app_context():
        import app.models  # noqa: F401

        db.drop_all()
        db.create_all()
