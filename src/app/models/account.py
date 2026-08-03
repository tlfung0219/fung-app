"""Accounts: the things a ledger entry can be posted against.

A user's money lives in an ``asset`` account. Its counterparty when money is
first placed into the system is a system-owned ``equity`` account ("opening
balances"), which is how double-entry bookkeeping represents "this money came
from outside the ledger" — see :mod:`app.services.accounts`.

An account has no ``balance`` column. The balance is *derived* by summing the
append-only ledger entries, so it can never drift from the history that
explains it.
"""

from datetime import datetime, timezone

from app.database import db
from app.models.ledger import LedgerEntry

ASSET = "asset"
LIABILITY = "liability"
EQUITY = "equity"
ACCOUNT_TYPES = (ASSET, LIABILITY, EQUITY)

# Types whose balance goes *up* on a debit. The rest are credit-normal.
DEBIT_NORMAL_TYPES = (ASSET,)

_TYPES_SQL = ", ".join(f"'{account_type}'" for account_type in ACCOUNT_TYPES)

# Slug of the system equity account money is opened against, per currency.
OPENING_BALANCES_SLUG = "system:opening-balances"

# Slug of the system clearing account that holds money mid-transfer, per
# currency. A pending transfer parks the sender's money here; settling it moves
# the money on to the recipient (completed) or back to the sender (failed), so
# this account nets to zero once nothing is in flight.
TRANSFERS_IN_FLIGHT_SLUG = "system:transfers-in-flight"


def opening_balances_slug(currency):
    return f"{OPENING_BALANCES_SLUG}:{currency}"


def transfers_in_flight_slug(currency):
    return f"{TRANSFERS_IN_FLIGHT_SLUG}:{currency}"


class Account(db.Model):
    __tablename__ = "accounts"
    __table_args__ = (
        db.CheckConstraint(f"type IN ({_TYPES_SQL})", name="ck_accounts_type"),
        db.CheckConstraint("length(currency) = 3", name="ck_accounts_currency"),
        # A user can't have two accounts with the same name. System accounts
        # have a NULL user_id, and SQLite treats NULLs as distinct here, so they
        # are excluded from this constraint and kept unique by ``slug`` instead.
        db.UniqueConstraint("user_id", "name", name="uq_accounts_user_name"),
    )

    id = db.Column(db.Integer, primary_key=True)
    # NULL for system accounts (e.g. opening balances), which belong to nobody.
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), index=True)
    name = db.Column(db.String, nullable=False)
    type = db.Column(db.String, nullable=False, default=ASSET)
    currency = db.Column(db.String(3), nullable=False)
    # Stable identifier for system accounts; NULL for user accounts.
    slug = db.Column(db.String, unique=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    @property
    def is_system(self):
        return self.user_id is None

    def signed_to_balance_minor(self, signed_total_minor):
        """Turn a raw (debits - credits) total into this account's balance."""
        if self.type in DEBIT_NORMAL_TYPES:
            return signed_total_minor
        return -signed_total_minor

    def balance_minor(self):
        """Current balance in minor units, summed from the ledger."""
        signed = LedgerEntry.signed_totals_minor([self.id]).get(self.id, 0)
        return self.signed_to_balance_minor(signed)

    @classmethod
    def balances_minor(cls, accounts):
        """Balances for several accounts in one query: id -> minor units."""
        signed_totals = LedgerEntry.signed_totals_minor(
            [account.id for account in accounts]
        )
        return {
            account.id: account.signed_to_balance_minor(
                signed_totals.get(account.id, 0)
            )
            for account in accounts
        }

    @classmethod
    def get_account_by_id(cls, account_id):
        return db.session.get(cls, account_id)

    @classmethod
    def get_all_accounts(cls):
        return cls.query.order_by(cls.id.desc()).all()

    @classmethod
    def get_accounts_for_user(cls, user_id):
        return cls.query.filter_by(user_id=user_id).order_by(cls.id.desc()).all()

    @classmethod
    def add_account(cls, user_id, name, currency, account_type=ASSET, slug=None):
        """Stage a new account. Flushes but does not commit.

        Opening an account and posting its opening balance have to land
        together, so the caller (``app.services.accounts``) owns the commit.
        """
        account = cls(
            user_id=user_id,
            name=name,
            currency=currency,
            type=account_type,
            slug=slug,
        )
        db.session.add(account)
        db.session.flush()
        return account

    @classmethod
    def get_or_add_system_account(cls, slug, name, currency, account_type):
        """Fetch the system account with this slug, creating it if needed.

        SQLite serialises writers, so the create-if-missing race is not
        reachable in practice; on another engine this would want an upsert.
        """
        account = cls.query.filter_by(slug=slug).first()
        if account is not None:
            return account
        return cls.add_account(
            user_id=None,
            name=name,
            currency=currency,
            account_type=account_type,
            slug=slug,
        )
