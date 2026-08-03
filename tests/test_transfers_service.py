"""Unit tests for the transfer state machine and the ledger rows behind it."""

import pytest

from app.database import db
from app.models import Account, LedgerTransaction, Transfer, User
from app.models.transfer import COMPLETED, FAILED, PENDING
from app.services import (
    InsufficientFundsError,
    InvalidTransferError,
    NotSenderError,
    TransferAlreadySettledError,
    UnknownAccountError,
    UnknownTransferError,
    create_transfer,
    open_account,
    settle_transfer,
)


@pytest.fixture
def pair(app):
    """Two funded accounts belonging to different users, inside an app context."""
    with app.app_context():
        alice = User.create_user("Alice", "alice@example.com")
        bob = User.create_user("Bob", "bob@example.com")
        db.session.commit()
        yield (
            open_account(alice.id, "Alice cash", opening_balance_minor=10000),
            open_account(bob.id, "Bob cash", opening_balance_minor=10000),
        )


def test_hold_is_posted_under_a_predictable_reference(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)

    assert transfer.status == PENDING
    assert transfer.settlement_reference is None
    hold = LedgerTransaction.get_transaction_by_reference(transfer.hold_reference)
    assert hold is not None
    assert {entry.account_id for entry in hold.entries} != {sender.id}
    assert sender.balance_minor() == 7500


def test_settlement_is_posted_under_a_predictable_reference(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)
    settle_transfer(transfer.id, COMPLETED, actor_account_id=sender.id)

    assert transfer.settlement_reference == f"transfer:{transfer.id}:completed"
    assert (
        LedgerTransaction.get_transaction_by_reference(transfer.settlement_reference)
        is not None
    )


def test_completed_moves_money_and_empties_the_clearing_account(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)
    in_flight = Account.query.filter_by(
        slug="system:transfers-in-flight:USD"
    ).one()
    assert in_flight.balance_minor() == 2500

    settle_transfer(transfer.id, COMPLETED, actor_account_id=sender.id)

    assert sender.balance_minor() == 7500
    assert recipient.balance_minor() == 12500
    assert in_flight.balance_minor() == 0


def test_failed_returns_the_money(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)

    settle_transfer(transfer.id, FAILED, actor_account_id=sender.id)

    assert transfer.status == FAILED
    assert transfer.settled_at is not None
    assert sender.balance_minor() == 10000
    assert recipient.balance_minor() == 10000


def test_only_the_sender_may_settle(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)

    with pytest.raises(NotSenderError):
        settle_transfer(transfer.id, COMPLETED, actor_account_id=recipient.id)

    assert Transfer.get_transfer_by_id(transfer.id).status == PENDING


def test_settling_twice_is_refused(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)
    settle_transfer(transfer.id, COMPLETED, actor_account_id=sender.id)

    with pytest.raises(TransferAlreadySettledError):
        settle_transfer(transfer.id, FAILED, actor_account_id=sender.id)

    assert recipient.balance_minor() == 12500


def test_pending_is_not_a_settlement(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)
    with pytest.raises(InvalidTransferError):
        settle_transfer(transfer.id, PENDING, actor_account_id=sender.id)


def test_unknown_transfer(pair):
    sender, _ = pair
    with pytest.raises(UnknownTransferError):
        settle_transfer(999, COMPLETED, actor_account_id=sender.id)


def test_insufficient_funds_leaves_no_transfer_row(pair):
    sender, recipient = pair
    with pytest.raises(InsufficientFundsError):
        create_transfer(sender.id, recipient.id, 10001)

    assert Transfer.query.count() == 0
    assert sender.balance_minor() == 10000


def test_pending_totals(pair):
    sender, recipient = pair
    create_transfer(sender.id, recipient.id, 2500)
    create_transfer(sender.id, recipient.id, 1000)

    assert Transfer.pending_outgoing_minor([sender.id]) == {sender.id: 3500}
    assert Transfer.pending_incoming_minor([recipient.id]) == {recipient.id: 3500}


def test_settled_transfers_drop_out_of_pending_totals(pair):
    sender, recipient = pair
    transfer = create_transfer(sender.id, recipient.id, 2500)
    settle_transfer(transfer.id, COMPLETED, actor_account_id=sender.id)

    assert Transfer.pending_outgoing_minor([sender.id]) == {}
    assert Transfer.pending_incoming_minor([recipient.id]) == {}


def test_unknown_accounts(pair):
    sender, _ = pair
    with pytest.raises(UnknownAccountError):
        create_transfer(sender.id, 999, 100)
    with pytest.raises(UnknownAccountError):
        create_transfer(999, sender.id, 100)


def test_system_accounts_cannot_transfer(pair):
    sender, _ = pair
    system = Account.query.filter_by(slug="system:opening-balances:USD").one()

    with pytest.raises(InvalidTransferError):
        create_transfer(sender.id, system.id, 100)
    with pytest.raises(InvalidTransferError):
        create_transfer(system.id, sender.id, 100)


def test_currency_mismatch(pair):
    sender, recipient = pair
    euros = open_account(
        recipient.user_id, "Euros", currency="EUR", opening_balance_minor=1000
    )

    with pytest.raises(InvalidTransferError):
        create_transfer(sender.id, euros.id, 100)


def test_non_positive_amount(pair):
    sender, recipient = pair
    with pytest.raises(InvalidTransferError):
        create_transfer(sender.id, recipient.id, 0)
    with pytest.raises(InvalidTransferError):
        create_transfer(sender.id, recipient.id, -100)


def test_same_account(pair):
    sender, _ = pair
    with pytest.raises(InvalidTransferError):
        create_transfer(sender.id, sender.id, 100)
