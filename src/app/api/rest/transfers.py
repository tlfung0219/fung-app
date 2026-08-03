from flask import Blueprint, jsonify, request
from pydantic import ValidationError

from app.api.rest.validation import submitted_fields, validation_error_response
from app.models import Transfer
from app.schemas import TransferCreate, TransferRead, TransferStatusUpdate
from app.services import (
    InsufficientFundsError,
    InvalidTransferError,
    NotSenderError,
    TransferAlreadySettledError,
    UnknownAccountError,
    UnknownTransferError,
    create_transfer,
    settle_transfer,
)
from app.services.money import to_minor

bp = Blueprint("transfers", __name__, url_prefix="/transfers")


@bp.route("/", methods=["GET", "POST"])
def transfers_collection():
    if request.method == "POST":
        try:
            payload = TransferCreate(**submitted_fields())
        except ValidationError as exc:
            return validation_error_response(exc)

        try:
            transfer = create_transfer(
                sender_account_id=payload.sender_account_id,
                recipient_account_id=payload.recipient_account_id,
                amount_minor=to_minor(payload.amount),
                memo=payload.memo,
            )
        except UnknownAccountError as exc:
            return jsonify({"error": str(exc)}), 404
        except InsufficientFundsError as exc:
            return jsonify({"error": str(exc)}), 422
        except InvalidTransferError as exc:
            return jsonify({"error": str(exc)}), 422

        return jsonify(TransferRead.from_transfer(transfer).model_dump(mode="json")), 201

    account_id = request.args.get("account_id", type=int)
    transfers = (
        Transfer.get_transfers_for_account(account_id)
        if account_id is not None
        else Transfer.get_all_transfers()
    )
    return jsonify(
        [TransferRead.from_transfer(transfer).model_dump(mode="json") for transfer in transfers]
    )


@bp.route("/<int:transfer_id>/", methods=["GET"])
def transfer_item(transfer_id):
    transfer = Transfer.get_transfer_by_id(transfer_id)
    if transfer is None:
        return jsonify({"error": "transfer not found"}), 404

    return jsonify(TransferRead.from_transfer(transfer).model_dump(mode="json"))


@bp.route("/<int:transfer_id>/status/", methods=["POST"])
def transfer_status(transfer_id):
    """Mark a pending transfer completed or failed. Sender only."""
    try:
        payload = TransferStatusUpdate(**submitted_fields())
    except ValidationError as exc:
        return validation_error_response(exc)

    try:
        transfer = settle_transfer(
            transfer_id=transfer_id,
            status=payload.status,
            actor_account_id=payload.actor_account_id,
        )
    except UnknownTransferError as exc:
        return jsonify({"error": str(exc)}), 404
    except NotSenderError as exc:
        return jsonify({"error": str(exc)}), 403
    except TransferAlreadySettledError as exc:
        return jsonify({"error": str(exc)}), 409
    except InvalidTransferError as exc:
        return jsonify({"error": str(exc)}), 422

    return jsonify(TransferRead.from_transfer(transfer).model_dump(mode="json"))
