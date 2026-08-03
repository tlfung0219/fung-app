from flask import Blueprint, jsonify, request
from pydantic import ValidationError

from app.api.rest.validation import submitted_fields, validation_error_response
from app.models import Account, LedgerEntry, Transfer
from app.schemas import AccountCreate, AccountRead, LedgerEntryRead
from app.services import (
    DuplicateAccountError,
    LedgerError,
    UnknownUserError,
    open_account,
)
from app.services.money import to_minor

bp = Blueprint("accounts", __name__, url_prefix="/accounts")


def _serialise(accounts):
    """Serialise accounts with their balances, batched into three queries."""
    account_ids = [account.id for account in accounts]
    balances = Account.balances_minor(accounts)
    incoming = Transfer.pending_incoming_minor(account_ids)
    outgoing = Transfer.pending_outgoing_minor(account_ids)
    return [
        AccountRead.from_account(
            account,
            balances[account.id],
            pending_incoming_minor=incoming.get(account.id, 0),
            pending_outgoing_minor=outgoing.get(account.id, 0),
        ).model_dump(mode="json")
        for account in accounts
    ]


@bp.route("/", methods=["GET", "POST"])
def accounts_collection():
    if request.method == "POST":
        try:
            payload = AccountCreate(**submitted_fields())
        except ValidationError as exc:
            return validation_error_response(exc)

        opening_balance_minor = (
            None
            if payload.opening_balance is None
            else to_minor(payload.opening_balance)
        )

        try:
            account = open_account(
                user_id=payload.user_id,
                name=payload.name,
                currency=payload.currency,
                opening_balance_minor=opening_balance_minor,
            )
        except UnknownUserError as exc:
            return jsonify({"error": str(exc)}), 404
        except DuplicateAccountError as exc:
            return jsonify({"error": str(exc)}), 409
        except LedgerError as exc:
            return jsonify({"error": str(exc)}), 422

        return jsonify(_serialise([account])[0]), 201

    user_id = request.args.get("user_id", type=int)
    accounts = (
        Account.get_accounts_for_user(user_id)
        if user_id is not None
        else Account.get_all_accounts()
    )
    return jsonify(_serialise(accounts))


@bp.route("/<int:account_id>/", methods=["GET"])
def account_item(account_id):
    account = Account.get_account_by_id(account_id)
    if account is None:
        return jsonify({"error": "account not found"}), 404

    return jsonify(_serialise([account])[0])


@bp.route("/<int:account_id>/entries/", methods=["GET"])
def account_entries(account_id):
    """The account's statement: every posting, oldest first, with a running balance."""
    account = Account.get_account_by_id(account_id)
    if account is None:
        return jsonify({"error": "account not found"}), 404

    running_signed = 0
    lines = []
    for entry in LedgerEntry.get_entries_for_account(account_id):
        running_signed += entry.signed_amount_minor
        balance_after = account.signed_to_balance_minor(running_signed)
        lines.append(
            LedgerEntryRead.from_entry(entry, balance_after).model_dump(mode="json")
        )

    return jsonify(lines)
