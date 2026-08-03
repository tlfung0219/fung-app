"""Transfers: the *state* of a money movement between two accounts.

This table is the one mutable piece of the money model, and deliberately so. A
transfer is a workflow — it starts ``pending`` and the sender later marks it
``completed`` or ``failed`` — so it needs a current status you can query.

What it is *not* is the record of the money itself. Every status this row can
reach is backed by an immutable ledger transaction, found by its reference:

    pending    -> "transfer:<id>:hold"        sender -> transfers in flight
    completed  -> "transfer:<id>:completed"   in flight -> recipient
    failed     -> "transfer:<id>:failed"      in flight -> sender (returned)

So the status column is a projection you could rebuild from the ledger; the
ledger is never a projection of this table. See :mod:`app.services.transfers`.
"""

from datetime import datetime, timezone

from sqlalchemy import func

from app.database import db

PENDING = "pending"
COMPLETED = "completed"
FAILED = "failed"
STATUSES = (PENDING, COMPLETED, FAILED)
# Statuses a pending transfer can be settled into. Both are final.
TERMINAL_STATUSES = (COMPLETED, FAILED)

_STATUSES_SQL = ", ".join(f"'{status}'" for status in STATUSES)


class Transfer(db.Model):
    __tablename__ = "transfers"
    __table_args__ = (
        db.CheckConstraint(f"status IN ({_STATUSES_SQL})", name="ck_transfers_status"),
        db.CheckConstraint("amount_minor > 0", name="ck_transfers_amount_positive"),
        db.CheckConstraint(
            "sender_account_id != recipient_account_id",
            name="ck_transfers_distinct_accounts",
        ),
    )

    id = db.Column(db.Integer, primary_key=True)
    sender_account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id"), nullable=False, index=True
    )
    recipient_account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id"), nullable=False, index=True
    )
    amount_minor = db.Column(db.Integer, nullable=False)
    currency = db.Column(db.String(3), nullable=False)
    status = db.Column(db.String, nullable=False, default=PENDING, index=True)
    memo = db.Column(db.String)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))
    settled_at = db.Column(db.DateTime)

    sender = db.relationship("Account", foreign_keys=[sender_account_id])
    recipient = db.relationship("Account", foreign_keys=[recipient_account_id])

    @property
    def is_pending(self):
        return self.status == PENDING

    @property
    def hold_reference(self):
        """Reference of the ledger transaction that held the sender's funds."""
        return f"transfer:{self.id}:hold"

    @property
    def settlement_reference(self):
        """Reference of the settling ledger transaction, or None while pending."""
        if self.status not in TERMINAL_STATUSES:
            return None
        return f"transfer:{self.id}:{self.status}"

    def counterparty_id(self, account_id):
        """The other account, from the point of view of ``account_id``."""
        return (
            self.recipient_account_id
            if account_id == self.sender_account_id
            else self.sender_account_id
        )

    @classmethod
    def get_transfer_by_id(cls, transfer_id):
        return db.session.get(cls, transfer_id)

    @classmethod
    def get_all_transfers(cls):
        return cls.query.order_by(cls.id.desc()).all()

    @classmethod
    def get_transfers_for_account(cls, account_id):
        """Everything this account sent or received, newest first."""
        return (
            cls.query.filter(
                db.or_(
                    cls.sender_account_id == account_id,
                    cls.recipient_account_id == account_id,
                )
            )
            .order_by(cls.id.desc())
            .all()
        )

    @classmethod
    def _pending_totals_minor(cls, column, account_ids):
        if not account_ids:
            return {}
        rows = (
            db.session.query(column, func.sum(cls.amount_minor))
            .filter(cls.status == PENDING, column.in_(account_ids))
            .group_by(column)
            .all()
        )
        return {account_id: int(total) for account_id, total in rows}

    @classmethod
    def pending_incoming_minor(cls, account_ids):
        """Money owed to these accounts by pending transfers — not spendable.

        These amounts are deliberately absent from the ledger until the sender
        settles, so they cannot be sent on. This is for display only.
        """
        return cls._pending_totals_minor(cls.recipient_account_id, account_ids)

    @classmethod
    def pending_outgoing_minor(cls, account_ids):
        """Money these accounts have in flight — already debited from them."""
        return cls._pending_totals_minor(cls.sender_account_id, account_ids)
