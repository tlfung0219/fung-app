"""Sending money between two accounts, as a two-step settled transfer.

A transfer never moves money directly from sender to recipient. It goes through
a system clearing account ("transfers in flight"), in two postings:

    create   credit sender      / debit  in flight    -> status pending
    complete debit  recipient   / credit in flight    -> status completed
    fail     debit  sender      / credit in flight    -> status failed

Two properties fall out of that shape rather than being policed after the fact:

* **The sender can't overdraw or double-spend.** The hold hits the ledger the
  moment the transfer is created, so the sender's balance already reflects every
  transfer they have in flight. A second transfer sees the reduced balance.
* **Pending credit can't be spent.** The recipient's account is untouched until
  the sender completes the transfer, so an incoming pending amount simply isn't
  in their balance and there is nothing to send on.

Nothing is ever edited out of the ledger: a failed transfer is a *return*
posting, so the hold and the return both stay on the statement.
"""

import logging
from datetime import datetime, timezone

from app.database import db
from app.models import Account, Transfer
from app.models.account import ASSET, transfers_in_flight_slug
from app.models.transfer import COMPLETED, PENDING, TERMINAL_STATUSES
from app.services.ledger import (
    InsufficientFundsError,
    LedgerError,
    Posting,
    post_transaction,
)
from app.services.money import to_major

logger = logging.getLogger(__name__)


class TransferError(Exception):
    """Base class for transfer failures."""


class UnknownAccountError(TransferError):
    """One side of the transfer doesn't exist."""


class UnknownTransferError(TransferError):
    """No transfer with that id."""


class InvalidTransferError(TransferError):
    """The two accounts can't transfer to each other."""


class NotSenderError(TransferError):
    """Only the sending account may settle a transfer."""


class TransferAlreadySettledError(TransferError):
    """The transfer has already been completed or failed."""


def _in_flight_account(currency):
    return Account.get_or_add_system_account(
        slug=transfers_in_flight_slug(currency),
        name=f"Transfers in flight ({currency})",
        currency=currency,
        account_type=ASSET,
    )


def _require_account(account_id, role):
    account = Account.get_account_by_id(account_id)
    if account is None:
        raise UnknownAccountError(f"no {role} account with id {account_id}")
    return account


def create_transfer(sender_account_id, recipient_account_id, amount_minor, memo=None):
    """Create a pending transfer and hold the money out of the sender's balance.

    Raises:
        UnknownAccountError: either account is missing.
        InvalidTransferError: same account both sides, a system account, or a
            currency mismatch.
        InsufficientFundsError: the sender's available balance is too low.
    """
    if amount_minor <= 0:
        raise InvalidTransferError("transfer amount must be positive")

    sender = _require_account(sender_account_id, "sender")
    recipient = _require_account(recipient_account_id, "recipient")

    if sender.id == recipient.id:
        raise InvalidTransferError("cannot transfer to the same account")
    if sender.is_system or recipient.is_system:
        raise InvalidTransferError("transfers must be between user accounts")
    if sender.currency != recipient.currency:
        raise InvalidTransferError(
            f"currency mismatch: {sender.currency} -> {recipient.currency}"
        )

    # Checked here so the sender gets a message in their own units;
    # post_transaction re-checks it as an invariant no code path can skip.
    available_minor = sender.balance_minor()
    if available_minor < amount_minor:
        raise InsufficientFundsError(
            f"available balance is {to_major(available_minor)} {sender.currency}, "
            f"cannot send {to_major(amount_minor)} {sender.currency}"
        )

    transfer = Transfer(
        sender_account_id=sender.id,
        recipient_account_id=recipient.id,
        amount_minor=amount_minor,
        currency=sender.currency,
        status=PENDING,
        memo=memo,
    )
    db.session.add(transfer)
    db.session.flush()  # assign the id the ledger reference is built from

    in_flight = _in_flight_account(sender.currency)

    try:
        # Commits the transfer row and its hold entries together.
        post_transaction(
            memo=f"Transfer #{transfer.id} held from {sender.name}",
            postings=[
                Posting.credit(sender, amount_minor),
                Posting.debit(in_flight, amount_minor),
            ],
            reference=transfer.hold_reference,
        )
    except LedgerError:
        db.session.rollback()
        raise

    logger.info(
        "created transfer id=%s %s -> %s amount_minor=%s %s",
        transfer.id,
        sender.id,
        recipient.id,
        amount_minor,
        sender.currency,
    )
    return transfer


def settle_transfer(transfer_id, status, actor_account_id):
    """Mark a pending transfer completed or failed, and post the settlement.

    ``actor_account_id`` must be the sending account — only the sender may
    settle. There is no auth in this app, so this is what "from the sender
    account only" means at the API level.

    Raises:
        UnknownTransferError: no such transfer.
        InvalidTransferError: ``status`` isn't a terminal status.
        NotSenderError: the actor isn't the sending account.
        TransferAlreadySettledError: the transfer isn't pending any more.
    """
    if status not in TERMINAL_STATUSES:
        raise InvalidTransferError(
            f"status must be one of {list(TERMINAL_STATUSES)}, got {status!r}"
        )

    transfer = Transfer.get_transfer_by_id(transfer_id)
    if transfer is None:
        raise UnknownTransferError(f"no transfer with id {transfer_id}")
    if transfer.sender_account_id != actor_account_id:
        raise NotSenderError("only the sending account can settle this transfer")
    if not transfer.is_pending:
        raise TransferAlreadySettledError(
            f"transfer #{transfer.id} is already {transfer.status}"
        )

    in_flight = _in_flight_account(transfer.currency)
    transfer.status = status
    transfer.settled_at = datetime.now(timezone.utc)

    if status == COMPLETED:
        # Money leaves the clearing account and lands on the recipient.
        memo = f"Transfer #{transfer.id} paid to {transfer.recipient.name}"
        destination = transfer.recipient
    else:
        # Failed: the held money goes back where it came from.
        memo = f"Transfer #{transfer.id} returned to {transfer.sender.name}"
        destination = transfer.sender

    try:
        # Commits the status change and its settlement entries together.
        post_transaction(
            memo=memo,
            postings=[
                Posting.debit(destination, transfer.amount_minor),
                Posting.credit(in_flight, transfer.amount_minor),
            ],
            reference=transfer.settlement_reference,
        )
    except LedgerError:
        db.session.rollback()
        raise

    logger.info("settled transfer id=%s status=%s", transfer.id, status)
    return transfer
