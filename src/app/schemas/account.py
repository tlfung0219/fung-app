from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.money import NonNegativeAmount
from app.services.money import to_major


class AccountCreate(BaseModel):
    """Request body for opening an account.

    ``opening_balance`` is in major units (dollars) because that's what a human
    types; leaving it out means "use the configured default".
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    user_id: int = Field(gt=0)
    name: str = Field(min_length=1, max_length=100)
    currency: str | None = Field(default=None, pattern=r"^[A-Za-z]{3}$")
    opening_balance: NonNegativeAmount | None = None

    @field_validator("currency")
    @classmethod
    def _normalise_currency(cls, value):
        return value.upper() if value else value


class AccountRead(BaseModel):
    """An account plus its derived balance.

    ``balance`` is the spendable balance: money held for the account's own
    pending transfers has already left it. ``pending_incoming`` is money owed to
    the account by transfers the sender hasn't settled — it is reported for
    display only and is deliberately *not* part of ``balance``, so it cannot be
    sent on.
    """

    id: int
    user_id: int | None
    name: str
    type: str
    currency: str
    balance: Decimal
    balance_minor: int
    pending_incoming: Decimal
    pending_incoming_minor: int
    pending_outgoing: Decimal
    pending_outgoing_minor: int
    created_at: datetime | None

    @classmethod
    def from_account(
        cls,
        account,
        balance_minor,
        pending_incoming_minor=0,
        pending_outgoing_minor=0,
    ):
        return cls(
            id=account.id,
            user_id=account.user_id,
            name=account.name,
            type=account.type,
            currency=account.currency,
            balance=to_major(balance_minor),
            balance_minor=balance_minor,
            pending_incoming=to_major(pending_incoming_minor),
            pending_incoming_minor=pending_incoming_minor,
            pending_outgoing=to_major(pending_outgoing_minor),
            pending_outgoing_minor=pending_outgoing_minor,
            created_at=account.created_at,
        )


class LedgerEntryRead(BaseModel):
    """One line of an account statement, with the balance it produced."""

    id: int
    transaction_id: int
    account_id: int
    memo: str
    direction: str
    amount: Decimal
    amount_minor: int
    currency: str
    balance_after: Decimal
    balance_after_minor: int
    created_at: datetime | None

    @classmethod
    def from_entry(cls, entry, balance_after_minor):
        return cls(
            id=entry.id,
            transaction_id=entry.transaction_id,
            account_id=entry.account_id,
            memo=entry.transaction.memo,
            direction=entry.direction,
            amount=to_major(entry.amount_minor),
            amount_minor=entry.amount_minor,
            currency=entry.currency,
            balance_after=to_major(balance_after_minor),
            balance_after_minor=balance_after_minor,
            created_at=entry.created_at,
        )
