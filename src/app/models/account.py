from datetime import datetime, timezone

from app.database import db


class Account(db.Model):
    __tablename__ = "accounts"

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    name = db.Column(db.String, nullable=False)
    created_at = db.Column(db.DateTime, default=lambda: datetime.now(timezone.utc))

    user = db.relationship("User", backref="accounts")

    @classmethod
    def get_all_accounts(cls):
        return cls.query.order_by(cls.id.desc()).all()

    @classmethod
    def get_account_by_id(cls, account_id):
        return db.session.get(cls, account_id)

    @classmethod
    def get_accounts_for_user(cls, user_id):
        return cls.query.filter_by(user_id=user_id).order_by(cls.id.desc()).all()

    @classmethod
    def get_balance(cls, account_id):
        from app.models.ledger_entry import LedgerEntry

        total = (
            db.session.query(db.func.coalesce(db.func.sum(LedgerEntry.amount_cents), 0))
            .filter(LedgerEntry.account_id == account_id)
            .scalar()
        )
        return int(total)

    @classmethod
    def get_ledger_entries(cls, account_id):
        from app.models.ledger_entry import LedgerEntry

        return (
            LedgerEntry.query.filter_by(account_id=account_id)
            .order_by(LedgerEntry.id.desc())
            .all()
        )

    @classmethod
    def create_account(cls, user_id, name, initial_balance_cents=0):
        from app.models.ledger_entry import LedgerEntry

        account = cls(user_id=user_id, name=name)
        db.session.add(account)
        db.session.flush()

        if initial_balance_cents > 0:
            db.session.add(
                LedgerEntry(account_id=account.id, amount_cents=initial_balance_cents)
            )

        db.session.commit()
        return account
