"""Posting to the ledger.

This is the only place in the app that writes ledger rows, and it refuses to
write an unbalanced one. Every posting goes through :func:`post_transaction`,
which validates the whole set of legs before anything is committed.
"""

import logging
from dataclasses import dataclass

from sqlalchemy.exc import IntegrityError

from app.database import db
from app.models import LedgerEntry, LedgerTransaction
from app.models.ledger import CREDIT, DEBIT

logger = logging.getLogger(__name__)


class LedgerError(Exception):
    """Base class for anything that stops a transaction being posted."""


class UnbalancedTransactionError(LedgerError):
    """Debits and credits don't agree, or the legs are otherwise invalid."""


class DuplicateTransactionError(LedgerError):
    """A transaction with this reference has already been posted."""


class InsufficientFundsError(LedgerError):
    """Posting this would push a user's account below zero."""


@dataclass(frozen=True)
class Posting:
    """One intended leg of a transaction, before it becomes a LedgerEntry."""

    account: object
    direction: str
    amount_minor: int

    @classmethod
    def debit(cls, account, amount_minor):
        return cls(account=account, direction=DEBIT, amount_minor=amount_minor)

    @classmethod
    def credit(cls, account, amount_minor):
        return cls(account=account, direction=CREDIT, amount_minor=amount_minor)


def _validate(postings):
    if len(postings) < 2:
        raise UnbalancedTransactionError(
            "a transaction needs at least two postings"
        )

    for posting in postings:
        if posting.direction not in (DEBIT, CREDIT):
            raise UnbalancedTransactionError(
                f"unknown posting direction {posting.direction!r}"
            )
        if not isinstance(posting.amount_minor, int) or posting.amount_minor <= 0:
            raise UnbalancedTransactionError(
                "posting amounts must be positive whole minor units"
            )

    currencies = {posting.account.currency for posting in postings}
    if len(currencies) > 1:
        raise UnbalancedTransactionError(
            f"cannot post across currencies: {sorted(currencies)}"
        )

    debits = sum(p.amount_minor for p in postings if p.direction == DEBIT)
    credits = sum(p.amount_minor for p in postings if p.direction == CREDIT)
    if debits != credits:
        raise UnbalancedTransactionError(
            f"debits ({debits}) do not equal credits ({credits})"
        )


def _check_no_negative_balances(postings):
    """No user-owned account may end up below zero.

    Checked here rather than at each call site so it holds for *every* way money
    can move, including ones added later. System accounts are exempt: a clearing
    or equity account swinging either way is normal bookkeeping, not an overdraft.
    """
    deltas = {}
    for posting in postings:
        account, delta = deltas.setdefault(posting.account.id, [posting.account, 0])
        signed = (
            posting.amount_minor
            if posting.direction == DEBIT
            else -posting.amount_minor
        )
        deltas[posting.account.id] = [account, delta + signed]

    # Balances as they stand now; the postings above haven't been written yet.
    current = LedgerEntry.signed_totals_minor(list(deltas))

    for account_id, (account, delta) in deltas.items():
        if account.is_system:
            continue
        resulting = account.signed_to_balance_minor(current.get(account_id, 0) + delta)
        if resulting < 0:
            raise InsufficientFundsError(
                f"account {account_id} would be short by {-resulting} minor units"
            )


def post_transaction(memo, postings, reference=None):
    """Append one balanced transaction to the ledger and commit it.

    Commits the whole session, so a caller can stage related rows (a transfer,
    an account) first and have them land atomically with these entries.

    Args:
        memo: human-readable description, shown on statements.
        postings: list of :class:`Posting`, debits and credits summing equal.
        reference: optional idempotency key, unique across all transactions.

    Raises:
        UnbalancedTransactionError: the postings don't form a valid transaction.
        InsufficientFundsError: a user's account would go negative.
        DuplicateTransactionError: ``reference`` has already been used.
    """
    _validate(postings)
    _check_no_negative_balances(postings)

    if reference is not None:
        existing = LedgerTransaction.get_transaction_by_reference(reference)
        if existing is not None:
            raise DuplicateTransactionError(
                f"transaction {reference!r} has already been posted"
            )

    transaction = LedgerTransaction(memo=memo, reference=reference)
    db.session.add(transaction)
    db.session.flush()

    for posting in postings:
        db.session.add(
            LedgerEntry(
                transaction_id=transaction.id,
                account_id=posting.account.id,
                direction=posting.direction,
                amount_minor=posting.amount_minor,
                currency=posting.account.currency,
            )
        )

    try:
        db.session.commit()
    except IntegrityError as exc:
        db.session.rollback()
        # The pre-check above is racy; the unique index is the real guarantee.
        raise DuplicateTransactionError(
            f"could not post transaction {reference!r}"
        ) from exc

    logger.info(
        "posted ledger transaction id=%s reference=%s legs=%d",
        transaction.id,
        reference,
        len(postings),
    )
    return transaction
