"""Append-only double-entry ledger tables.

A ``LedgerTransaction`` is one balanced event; a ``LedgerEntry`` is one leg of
it (a posting). Every transaction has at least two entries whose debits and
credits sum to the same amount, so the ledger is always self-balancing.

Nothing here ever updates or deletes a row — a mistake is corrected by posting a
reversing transaction, never by editing history. SQLite triggers installed right
after the tables are created enforce that at the database level, so a stray
UPDATE/DELETE (from the admin panel, a shell, a future bug) aborts instead of
silently rewriting the balance.

Amounts are integer minor units (cents) so no balance ever goes through a float.
"""

from datetime import datetime, timezone

from sqlalchemy import DDL, case, event, func

from app.database import db

DEBIT = "debit"
CREDIT = "credit"
DIRECTIONS = (DEBIT, CREDIT)

_DIRECTIONS_SQL = ", ".join(f"'{direction}'" for direction in DIRECTIONS)


class LedgerTransaction(db.Model):
    """One balanced financial event, e.g. "opening balance for account 3"."""

    __tablename__ = "ledger_transactions"

    id = db.Column(db.Integer, primary_key=True)
    memo = db.Column(db.String, nullable=False)
    # Optional idempotency key. Unique, so the same real-world event can only be
    # posted once (e.g. "opening-balance:7").
    reference = db.Column(db.String, unique=True)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    entries = db.relationship(
        "LedgerEntry", back_populates="transaction", lazy="selectin"
    )

    @classmethod
    def get_transaction_by_id(cls, transaction_id):
        return db.session.get(cls, transaction_id)

    @classmethod
    def get_transaction_by_reference(cls, reference):
        return cls.query.filter_by(reference=reference).first()


class LedgerEntry(db.Model):
    """One leg of a transaction: this account was debited/credited this much."""

    __tablename__ = "ledger_entries"
    __table_args__ = (
        db.CheckConstraint(
            f"direction IN ({_DIRECTIONS_SQL})", name="ck_ledger_entries_direction"
        ),
        db.CheckConstraint("amount_minor > 0", name="ck_ledger_entries_amount_positive"),
    )

    id = db.Column(db.Integer, primary_key=True)
    transaction_id = db.Column(
        db.Integer,
        db.ForeignKey("ledger_transactions.id"),
        nullable=False,
        index=True,
    )
    account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id"), nullable=False, index=True
    )
    direction = db.Column(db.String, nullable=False)
    amount_minor = db.Column(db.Integer, nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    transaction = db.relationship("LedgerTransaction", back_populates="entries")

    @property
    def signed_amount_minor(self):
        """Debits positive, credits negative."""
        return self.amount_minor if self.direction == DEBIT else -self.amount_minor

    @classmethod
    def signed_totals_minor(cls, account_ids):
        """Map account id -> (debits - credits), in minor units.

        Accounts with no entries are absent from the result; callers should
        treat a missing key as zero. Converting this raw signed total into a
        balance the account's owner would recognise is the account's job (see
        ``Account.signed_to_balance_minor``), because the sign depends on
        whether the account is debit- or credit-normal.
        """
        if not account_ids:
            return {}

        signed_sum = func.coalesce(
            func.sum(
                case(
                    (cls.direction == DEBIT, cls.amount_minor),
                    else_=-cls.amount_minor,
                )
            ),
            0,
        )
        rows = (
            db.session.query(cls.account_id, signed_sum)
            .filter(cls.account_id.in_(account_ids))
            .group_by(cls.account_id)
            .all()
        )
        return {account_id: int(total) for account_id, total in rows}

    @classmethod
    def get_entries_for_account(cls, account_id):
        """Every posting touching this account, oldest first (statement order)."""
        return cls.query.filter_by(account_id=account_id).order_by(cls.id.asc()).all()


def _install_append_only_triggers(model):
    """Abort any UPDATE/DELETE against the model's table at the DB level."""
    table = model.__table__
    for operation in ("UPDATE", "DELETE"):
        statement = DDL(
            f"CREATE TRIGGER IF NOT EXISTS {table.name}_no_{operation.lower()} "
            f"BEFORE {operation} ON {table.name} "
            f"BEGIN SELECT RAISE(ABORT, '{table.name} is append-only'); END;"
        )
        event.listen(
            table, "after_create", statement.execute_if(dialect="sqlite")
        )


_install_append_only_triggers(LedgerTransaction)
_install_append_only_triggers(LedgerEntry)
