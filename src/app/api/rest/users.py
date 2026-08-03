from flask import Blueprint, jsonify, request
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.api.rest.validation import validation_error_response
from app.database import db
from app.models import User
from app.schemas import UserCreate, UserRead

bp = Blueprint("users", __name__, url_prefix="/users")


@bp.route("/", methods=["GET", "POST"])
def users_collection():
    if request.method == "POST":
        try:
            payload = UserCreate(**request.form.to_dict())
        except ValidationError as exc:
            return validation_error_response(exc)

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
