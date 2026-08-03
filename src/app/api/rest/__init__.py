from app.api.rest.accounts import bp as accounts_bp
from app.api.rest.transfers import bp as transfers_bp
from app.api.rest.users import bp as users_bp


def register_routes(app):
    app.register_blueprint(users_bp)
    app.register_blueprint(accounts_bp)
    app.register_blueprint(transfers_bp)
