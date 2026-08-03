from app.api.rest.users import bp as users_bp


def register_routes(app):
    app.register_blueprint(users_bp)
