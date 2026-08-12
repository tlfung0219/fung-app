from datetime import datetime, timezone

from app.database import db


class InsufficientFundsError(Exception):
    pass


class Transfer(db.Model):
    __tablename__ = "transfers"

    id = db.Column(db.Integer, primary_key=True)
    from_account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id"), nullable=False, index=True
    )
    to_account_id = db.Column(
        db.Integer, db.ForeignKey("accounts.id"), nullable=False, index=True
    )
    amount_cents = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    __table_args__ = (
        db.CheckConstraint("amount_cents > 0", name="ck_transfers_amount_positive"),
        db.CheckConstraint(
            "from_account_id != to_account_id", name="ck_transfers_different_accounts"
        ),
    )

    from_account = db.relationship("Account", foreign_keys=[from_account_id])
    to_account = db.relationship("Account", foreign_keys=[to_account_id])
    ledger_entries = db.relationship("LedgerEntry", backref="transfer")

    @classmethod
    def get_all_transfers(cls):
        return cls.query.order_by(cls.id.desc()).all()

    @classmethod
    def get_transfer_by_id(cls, transfer_id):
        return db.session.get(cls, transfer_id)

    @classmethod
    def get_transfers_for_account(cls, account_id):
        return (
            cls.query.filter(
                db.or_(cls.from_account_id == account_id, cls.to_account_id == account_id)
            )
            .order_by(cls.id.desc())
            .all()
        )

    @classmethod
    def create_transfer(cls, from_account_id, to_account_id, amount_cents):
        from app.models.account import Account
        from app.models.ledger_entry import LedgerEntry

        if amount_cents > Account.get_balance(from_account_id):
            raise InsufficientFundsError("insufficient funds")

        transfer = cls(
            from_account_id=from_account_id,
            to_account_id=to_account_id,
            amount_cents=amount_cents,
        )
        db.session.add(transfer)
        db.session.flush()

        db.session.add_all(
            [
                LedgerEntry(
                    account_id=from_account_id,
                    transfer_id=transfer.id,
                    amount_cents=-amount_cents,
                ),
                LedgerEntry(
                    account_id=to_account_id,
                    transfer_id=transfer.id,
                    amount_cents=amount_cents,
                ),
            ]
        )
        db.session.commit()
        return transfer
