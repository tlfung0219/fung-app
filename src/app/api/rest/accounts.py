from flask import Blueprint, jsonify

from app.api.rest.transfers import serialize_transfer
from app.models import Account, Transfer
from app.schemas import AccountRead

bp = Blueprint("accounts", __name__, url_prefix="/accounts")


def serialize_account(account):
    return AccountRead.model_validate(
        {
            "id": account.id,
            "user_id": account.user_id,
            "name": account.name,
            "created_at": account.created_at,
            "balance_cents": Account.get_balance(account.id),
        }
    ).model_dump(mode="json")


@bp.route("/", methods=["GET"])
def accounts_collection():
    all_accounts = Account.get_all_accounts()
    return jsonify([serialize_account(account) for account in all_accounts])


@bp.route("/<int:account_id>/", methods=["GET"])
def account_item(account_id):
    account = Account.get_account_by_id(account_id)
    if account is None:
        return jsonify({"error": "account not found"}), 404

    return jsonify(serialize_account(account))


@bp.route("/<int:account_id>/transfers/", methods=["GET"])
def account_transfers(account_id):
    account = Account.get_account_by_id(account_id)
    if account is None:
        return jsonify({"error": "account not found"}), 404

    transfers = Transfer.get_transfers_for_account(account_id)
    return jsonify([serialize_transfer(t) for t in transfers])
