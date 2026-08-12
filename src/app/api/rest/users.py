from flask import Blueprint, jsonify, request
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.api.rest.accounts import serialize_account
from app.database import db
from app.models import Account, User
from app.schemas import AccountCreate, UserCreate, UserRead

bp = Blueprint("users", __name__, url_prefix="/users")


@bp.route("/", methods=["GET", "POST"])
def users_collection():
    if request.method == "POST":
        try:
            payload = UserCreate(**request.form.to_dict())
        except ValidationError as exc:
            return jsonify({"error": exc.errors(include_url=False)}), 400

        try:
            user = User.create_user(payload.name, payload.email)
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "email already exists"}), 409

        return jsonify(UserRead.model_validate(user).model_dump(mode="json")), 201

    all_users = User.get_all_users()
    return jsonify(
        [UserRead.model_validate(user).model_dump(mode="json") for user in all_users]
    )


@bp.route("/<int:user_id>/", methods=["GET"])
def user_item(user_id):
    user = User.get_user_by_id(user_id)
    if user is None:
        return jsonify({"error": "user not found"}), 404

    return jsonify(UserRead.model_validate(user).model_dump(mode="json"))


@bp.route("/<int:user_id>/accounts/", methods=["GET", "POST"])
def user_accounts(user_id):
    user = User.get_user_by_id(user_id)
    if user is None:
        return jsonify({"error": "user not found"}), 404

    if request.method == "POST":
        try:
            payload = AccountCreate(**request.form.to_dict())
        except ValidationError as exc:
            return jsonify({"error": exc.errors(include_url=False)}), 400

        account = Account.create_account(user_id, payload.name, payload.initial_balance_cents)
        return jsonify(serialize_account(account)), 201

    accounts = Account.get_accounts_for_user(user_id)
    return jsonify([serialize_account(account) for account in accounts])
