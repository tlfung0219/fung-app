"""Unit tests for the ledger itself: balance, invariants, append-only-ness."""

from decimal import Decimal

import pytest
from sqlalchemy import text

from app.database import db
from app.models import Account, LedgerEntry, LedgerTransaction, User
from app.models.account import ASSET, EQUITY
from app.services import (
    DuplicateTransactionError,
    InsufficientFundsError,
    Posting,
    UnbalancedTransactionError,
    create_transfer,
    open_account,
    post_transaction,
)
from app.services.money import to_major, to_minor


@pytest.fixture
def ctx(app):
    with app.app_context():
        yield


@pytest.fixture
def accounts(ctx):
    """A funded user asset account and a system equity counterparty."""
    user = User.create_user("Alice", "alice@example.com")
    cash = Account.add_account(user.id, "Cash", "USD", ASSET)
    equity = Account.get_or_add_system_account(
        "system:test-equity", "Equity", "USD", EQUITY
    )
    db.session.commit()
    return cash, equity


def test_to_minor_and_back():
    assert to_minor(Decimal("12.34")) == 1234
    assert to_minor(Decimal("0")) == 0
    assert to_minor(Decimal("1000000.99")) == 100000099
    assert to_major(1234) == Decimal("12.34")
    assert to_major(0) == Decimal("0.00")


def test_post_transaction_records_both_legs(accounts):
    cash, equity = accounts

    transaction = post_transaction(
        memo="Funding",
        postings=[Posting.debit(cash, 5000), Posting.credit(equity, 5000)],
    )

    assert len(transaction.entries) == 2
    assert cash.balance_minor() == 5000
    # Equity is credit-normal, so a credit raises its balance too.
    assert equity.balance_minor() == 5000


def test_balance_is_the_sum_of_many_postings(accounts):
    cash, equity = accounts

    post_transaction("a", [Posting.debit(cash, 5000), Posting.credit(equity, 5000)])
    post_transaction("b", [Posting.debit(cash, 250), Posting.credit(equity, 250)])
    post_transaction("c", [Posting.credit(cash, 1000), Posting.debit(equity, 1000)])

    assert cash.balance_minor() == 5000 + 250 - 1000
    assert equity.balance_minor() == 4250


def test_a_reversal_undoes_a_posting_without_deleting_it(accounts):
    cash, equity = accounts

    post_transaction("oops", [Posting.debit(cash, 5000), Posting.credit(equity, 5000)])
    post_transaction(
        "reversal of oops",
        [Posting.credit(cash, 5000), Posting.debit(equity, 5000)],
    )

    assert cash.balance_minor() == 0
    # The history is still all there — that's the point of append-only.
    assert len(LedgerEntry.get_entries_for_account(cash.id)) == 2


def test_unbalanced_postings_are_rejected(accounts):
    cash, equity = accounts

    with pytest.raises(UnbalancedTransactionError):
        post_transaction(
            "bad", [Posting.debit(cash, 5000), Posting.credit(equity, 4000)]
        )

    assert LedgerTransaction.query.count() == 0
    assert LedgerEntry.query.count() == 0


def test_single_leg_transaction_is_rejected(accounts):
    cash, _ = accounts
    with pytest.raises(UnbalancedTransactionError):
        post_transaction("bad", [Posting.debit(cash, 5000)])


def test_non_positive_amount_is_rejected(accounts):
    cash, equity = accounts
    with pytest.raises(UnbalancedTransactionError):
        post_transaction("bad", [Posting.debit(cash, 0), Posting.credit(equity, 0)])
    with pytest.raises(UnbalancedTransactionError):
        post_transaction(
            "bad", [Posting.debit(cash, -100), Posting.credit(equity, -100)]
        )


def test_cross_currency_postings_are_rejected(ctx, accounts):
    cash, _ = accounts
    euros = Account.get_or_add_system_account(
        "system:test-equity-eur", "Equity EUR", "EUR", EQUITY
    )
    db.session.commit()

    with pytest.raises(UnbalancedTransactionError):
        post_transaction("bad", [Posting.debit(cash, 100), Posting.credit(euros, 100)])


def test_reference_makes_posting_idempotent(accounts):
    cash, equity = accounts
    postings = [Posting.debit(cash, 5000), Posting.credit(equity, 5000)]

    post_transaction("once", postings, reference="event-1")
    with pytest.raises(DuplicateTransactionError):
        post_transaction("twice", postings, reference="event-1")

    assert cash.balance_minor() == 5000


def test_ledger_entries_cannot_be_updated(accounts):
    cash, equity = accounts
    post_transaction("f", [Posting.debit(cash, 5000), Posting.credit(equity, 5000)])
    entry = LedgerEntry.query.first()

    with pytest.raises(Exception, match="append-only"):
        db.session.execute(
            text("UPDATE ledger_entries SET amount_minor = 999999 WHERE id = :id"),
            {"id": entry.id},
        )
    db.session.rollback()
    assert cash.balance_minor() == 5000


def test_ledger_entries_cannot_be_deleted(accounts):
    cash, equity = accounts
    post_transaction("f", [Posting.debit(cash, 5000), Posting.credit(equity, 5000)])

    with pytest.raises(Exception, match="append-only"):
        db.session.execute(text("DELETE FROM ledger_entries"))
    db.session.rollback()
    assert cash.balance_minor() == 5000


def test_ledger_transactions_cannot_be_updated(accounts):
    cash, equity = accounts
    post_transaction("f", [Posting.debit(cash, 5000), Posting.credit(equity, 5000)])

    with pytest.raises(Exception, match="append-only"):
        db.session.execute(text("UPDATE ledger_transactions SET memo = 'edited'"))
    db.session.rollback()


def test_open_account_is_atomic_when_the_posting_fails(ctx, monkeypatch):
    """If the opening transaction can't be posted, no account is left behind."""
    user = User.create_user("Alice", "alice@example.com")
    db.session.commit()

    monkeypatch.setattr(
        "app.services.accounts.post_transaction",
        lambda *args, **kwargs: (_ for _ in ()).throw(
            UnbalancedTransactionError("boom")
        ),
    )

    with pytest.raises(UnbalancedTransactionError):
        open_account(user_id=user.id, name="Checking")

    assert Account.get_accounts_for_user(user.id) == []


def test_the_whole_ledger_nets_to_zero(ctx):
    """Across every account, debits and credits always cancel out."""
    user = User.create_user("Alice", "alice@example.com")
    db.session.commit()
    checking = open_account(user_id=user.id, name="Checking")
    savings = open_account(user_id=user.id, name="Savings", opening_balance_minor=7500)
    # Including while money is mid-transfer and parked in the clearing account.
    create_transfer(savings.id, checking.id, 2500)

    signed_totals = LedgerEntry.signed_totals_minor(
        [account.id for account in Account.get_all_accounts()]
    )
    assert sum(signed_totals.values()) == 0


def test_a_user_account_cannot_be_pushed_negative(accounts):
    """The invariant lives in post_transaction, so no caller can skip it."""
    cash, equity = accounts
    post_transaction("f", [Posting.debit(cash, 5000), Posting.credit(equity, 5000)])

    with pytest.raises(InsufficientFundsError):
        post_transaction(
            "overdraw", [Posting.credit(cash, 5001), Posting.debit(equity, 5001)]
        )

    assert cash.balance_minor() == 5000
    assert LedgerEntry.query.filter_by(account_id=cash.id).count() == 1


def test_spending_to_exactly_zero_is_allowed(accounts):
    cash, equity = accounts
    post_transaction("f", [Posting.debit(cash, 5000), Posting.credit(equity, 5000)])
    post_transaction("s", [Posting.credit(cash, 5000), Posting.debit(equity, 5000)])
    assert cash.balance_minor() == 0


def test_system_accounts_are_exempt_from_the_negative_check(ctx, accounts):
    """A clearing or equity account legitimately swings either way."""
    _, equity = accounts
    clearing = Account.get_or_add_system_account(
        "system:test-clearing", "Clearing", "USD", ASSET
    )
    db.session.commit()

    post_transaction(
        "system to system",
        [Posting.debit(equity, 5000), Posting.credit(clearing, 5000)],
    )

    assert equity.balance_minor() == -5000
    assert clearing.balance_minor() == -5000
