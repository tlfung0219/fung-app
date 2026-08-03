from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.schemas.money import PositiveAmount
from app.services.money import to_major


class TransferCreate(BaseModel):
    """Request body for sending money."""

    model_config = ConfigDict(str_strip_whitespace=True)

    sender_account_id: int = Field(gt=0)
    recipient_account_id: int = Field(gt=0)
    amount: PositiveAmount
    memo: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def _distinct_accounts(self):
        if self.sender_account_id == self.recipient_account_id:
            raise ValueError("sender and recipient must be different accounts")
        return self


class TransferStatusUpdate(BaseModel):
    """Request body for settling a transfer.

    ``actor_account_id`` is the account claiming to make the change; the service
    rejects it unless it is the sender.
    """

    status: Literal["completed", "failed"]
    actor_account_id: int = Field(gt=0)


class TransferRead(BaseModel):
    """A transfer, with both counterparties named for display."""

    id: int
    sender_account_id: int
    sender_name: str
    recipient_account_id: int
    recipient_name: str
    amount: Decimal
    amount_minor: int
    currency: str
    status: str
    memo: str | None
    # Where to find the immutable ledger transactions behind this row.
    hold_reference: str
    settlement_reference: str | None
    created_at: datetime | None
    settled_at: datetime | None

    @classmethod
    def from_transfer(cls, transfer):
        return cls(
            id=transfer.id,
            sender_account_id=transfer.sender_account_id,
            sender_name=transfer.sender.name,
            recipient_account_id=transfer.recipient_account_id,
            recipient_name=transfer.recipient.name,
            amount=to_major(transfer.amount_minor),
            amount_minor=transfer.amount_minor,
            currency=transfer.currency,
            status=transfer.status,
            memo=transfer.memo,
            hold_reference=transfer.hold_reference,
            settlement_reference=transfer.settlement_reference,
            created_at=transfer.created_at,
            settled_at=transfer.settled_at,
        )
