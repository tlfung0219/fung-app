from flask import Flask, render_template
from flask_admin import Admin
from flask_admin.contrib.sqla import ModelView
from flask_admin.theme import Bootstrap4Theme

from app.api.rest import register_routes
from app.database import db
from app.database.setup import init_db
from app.models import Account, LedgerEntry, Transfer, User


def create_app(config_overrides=None):
    app = Flask(__name__)
    app.config.update(
        SQLALCHEMY_DATABASE_URI="sqlite:///users.db",
        SQLALCHEMY_TRACK_MODIFICATIONS=False,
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
        return render_template("user.html", user_id=user_id)

    @app.route("/accounts")
    def accounts_page():
        return render_template("accounts.html")

    admin = Admin(app, name="Admin", theme=Bootstrap4Theme())
    admin.add_view(ModelView(User, db))
    admin.add_view(ModelView(Account, db))
    admin.add_view(ModelView(Transfer, db))
    admin.add_view(ModelView(LedgerEntry, db))

    return app
