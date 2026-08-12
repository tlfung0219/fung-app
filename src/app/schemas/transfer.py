from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator


class TransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount_cents: int = Field(gt=0)

    @model_validator(mode="after")
    def check_different_accounts(self):
        if self.from_account_id == self.to_account_id:
            raise ValueError("from_account_id and to_account_id must differ")
        return self


class LedgerEntryRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    transfer_id: int
    account_id: int
    amount_cents: int
    created_at: datetime


class TransferRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    from_account_id: int
    to_account_id: int
    from_account_name: str
    to_account_name: str
    amount_cents: int
    created_at: datetime
    ledger_entries: list[LedgerEntryRead] = []
