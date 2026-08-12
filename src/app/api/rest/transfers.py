from flask import Blueprint, jsonify, request
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError

from app.database import db
from app.models import Account, Transfer
from app.models.transfer import InsufficientFundsError
from app.schemas import TransferCreate, TransferRead

bp = Blueprint("transfers", __name__, url_prefix="/transfers")


def serialize_transfer(transfer):
    return TransferRead.model_validate(
        {
            "id": transfer.id,
            "from_account_id": transfer.from_account_id,
            "to_account_id": transfer.to_account_id,
            "from_account_name": transfer.from_account.name,
            "to_account_name": transfer.to_account.name,
            "amount_cents": transfer.amount_cents,
            "created_at": transfer.created_at,
            "ledger_entries": transfer.ledger_entries,
        }
    ).model_dump(mode="json")


@bp.route("/", methods=["GET", "POST"])
def transfers_collection():
    if request.method == "POST":
        try:
            payload = TransferCreate(**request.form.to_dict())
        except ValidationError as exc:
            return jsonify(
                {"error": exc.errors(include_url=False, include_context=False)}
            ), 400

        from_account = Account.get_account_by_id(payload.from_account_id)
        if from_account is None:
            return jsonify({"error": "from_account not found"}), 404

        to_account = Account.get_account_by_id(payload.to_account_id)
        if to_account is None:
            return jsonify({"error": "to_account not found"}), 404

        try:
            transfer = Transfer.create_transfer(
                payload.from_account_id, payload.to_account_id, payload.amount_cents
            )
        except InsufficientFundsError:
            db.session.rollback()
            return jsonify({"error": "insufficient funds"}), 409
        except IntegrityError:
            db.session.rollback()
            return jsonify({"error": "transfer could not be completed"}), 409

        return jsonify(serialize_transfer(transfer)), 201

    all_transfers = Transfer.get_all_transfers()
    return jsonify([serialize_transfer(t) for t in all_transfers])


@bp.route("/<int:transfer_id>/", methods=["GET"])
def transfer_item(transfer_id):
    transfer = Transfer.get_transfer_by_id(transfer_id)
    if transfer is None:
        return jsonify({"error": "transfer not found"}), 404

    return jsonify(serialize_transfer(transfer))
