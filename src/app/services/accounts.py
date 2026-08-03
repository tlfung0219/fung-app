"""Opening an account, with its default starting balance.

Creating the account row and posting its opening balance are one unit of work:
``Account.add_account`` only flushes, and ``post_transaction`` commits both. If
the posting fails, the account never existed either — there is no window in
which an account exists without the entry explaining its balance.
"""

import logging

from flask import current_app
from sqlalchemy.exc import IntegrityError

from app.database import db
from app.models import Account, User
from app.models.account import ASSET, EQUITY, opening_balances_slug
from app.services.ledger import LedgerError, Posting, post_transaction

logger = logging.getLogger(__name__)


class AccountError(Exception):
    """Base class for account-opening failures."""


class UnknownUserError(AccountError):
    """No user with that id."""


class DuplicateAccountError(AccountError):
    """That user already has an account with this name."""


def default_currency():
    return current_app.config["DEFAULT_ACCOUNT_CURRENCY"]


def default_opening_balance_minor():
    return current_app.config["DEFAULT_OPENING_BALANCE_MINOR"]


def open_account(user_id, name, currency=None, opening_balance_minor=None):
    """Open an asset account for a user and fund it with its opening balance.

    ``currency`` and ``opening_balance_minor`` fall back to the app config
    (``DEFAULT_ACCOUNT_CURRENCY`` / ``DEFAULT_OPENING_BALANCE_MINOR``), which is
    what gives a new account its default money.

    Raises:
        UnknownUserError: ``user_id`` doesn't exist.
        DuplicateAccountError: the user already has an account with this name.
        ValueError: the opening balance is negative.
        LedgerError: the opening transaction could not be posted.
    """
    if User.get_user_by_id(user_id) is None:
        raise UnknownUserError(f"no user with id {user_id}")

    currency = currency or default_currency()
    if opening_balance_minor is None:
        opening_balance_minor = default_opening_balance_minor()
    if opening_balance_minor < 0:
        raise ValueError("opening balance must not be negative")

    try:
        account = Account.add_account(
            user_id=user_id, name=name, currency=currency, account_type=ASSET
        )
    except IntegrityError as exc:
        db.session.rollback()
        raise DuplicateAccountError(
            f"user {user_id} already has an account named {name!r}"
        ) from exc

    if opening_balance_minor == 0:
        db.session.commit()
        logger.info("opened account id=%s user_id=%s with no opening balance",
                    account.id, user_id)
        return account

    # Money entering the ledger for the first time is credited to a system
    # equity account, so the books stay balanced against the outside world.
    opening_balances = Account.get_or_add_system_account(
        slug=opening_balances_slug(currency),
        name=f"Opening balances ({currency})",
        currency=currency,
        account_type=EQUITY,
    )

    try:
        post_transaction(
            memo=f"Opening balance for {name}",
            postings=[
                Posting.debit(account, opening_balance_minor),
                Posting.credit(opening_balances, opening_balance_minor),
            ],
            reference=f"opening-balance:{account.id}",
        )
    except LedgerError:
        db.session.rollback()
        raise

    logger.info(
        "opened account id=%s user_id=%s opening_balance_minor=%s %s",
        account.id,
        user_id,
        opening_balance_minor,
        currency,
    )
    return account
