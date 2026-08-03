"""Reusable pydantic types for money amounts submitted by humans.

Amounts arrive in major units ("250.75") because that's what a person types.
These types reject anything the ledger couldn't represent exactly, so a bad
amount fails at the API boundary rather than after a lossy conversion.
"""

from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator


def _representable(value):
    if not value.is_finite():
        raise ValueError("must be a finite amount")
    if value.as_tuple().exponent < -2:
        raise ValueError("supports at most 2 decimal places")
    return value


def _non_negative(value):
    if value < 0:
        raise ValueError("must not be negative")
    return value


def _positive(value):
    if value <= 0:
        raise ValueError("must be greater than zero")
    return value


NonNegativeAmount = Annotated[
    Decimal, AfterValidator(_representable), AfterValidator(_non_negative)
]
PositiveAmount = Annotated[
    Decimal, AfterValidator(_representable), AfterValidator(_positive)
]
