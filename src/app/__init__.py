from flask import Flask, render_template
from flask_admin import Admin
from flask_admin.contrib.sqla import ModelView
from flask_admin.theme import Bootstrap4Theme

from app.api.rest import register_routes
from app.database import db
from app.database.setup import init_db
from app.models import Account, LedgerEntry, LedgerTransaction, Transfer, User
from app.services.money import to_major


class ReadOnlyModelView(ModelView):
    """Admin view for rows only the app should write: look, don't touch.

    The ledger tables have database triggers that abort UPDATE/DELETE, so
    offering those buttons would only produce confusing errors. Transfers are
    read-only for a different reason: flipping a status here would change what
    the app reports without posting the settlement entries that back it.
    """

    can_create = False
    can_edit = False
    can_delete = False


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///users.db",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
        # Money a new account is opened with, in minor units (1000 = $10.00).
        DEFAULT_OPENING_BALANCE_MINOR=1000,
        DEFAULT_ACCOUNT_CURRENCY="USD",
    )
    if config_overrides:
        app.config.update(config_overrides)

    db.init_app(app)
    init_db(app)

    register_routes(app)

    @app.route("/")
    def index():
        return render_template("index.html")

    @app.route("/user/<int:user_id>")
    def user_page(user_id):
        return render_template(
            "user.html",
            user_id=user_id,
            default_currency=app.config["DEFAULT_ACCOUNT_CURRENCY"],
            default_opening_balance=to_major(
                app.config["DEFAULT_OPENING_BALANCE_MINOR"]
            ),
        )

    @app.route("/account/<int:account_id>")
    def account_page(account_id):
        return render_template("account.html", account_id=account_id)

    admin = Admin(app, name="Admin", theme=Bootstrap4Theme())
    admin.add_view(ModelView(User, db))
    admin.add_view(ModelView(Account, db))
    admin.add_view(ReadOnlyModelView(Transfer, db))
    admin.add_view(ReadOnlyModelView(LedgerTransaction, db))
    admin.add_view(ReadOnlyModelView(LedgerEntry, db))

    return app
