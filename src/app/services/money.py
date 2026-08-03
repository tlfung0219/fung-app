"""Conversion between human amounts (12.34) and stored minor units (1234).

Money is stored and summed as integers everywhere below the API boundary;
``Decimal`` only appears at the edges where humans read and type amounts. There
is no float in the path at any point.
"""

from decimal import ROUND_HALF_UP, Decimal

MINOR_UNITS_PER_MAJOR = 100
_CENTS = Decimal("0.01")


def to_minor(amount):
    """Decimal("12.34") -> 1234. Rounds half-up as a safety net."""
    quantized = Decimal(amount).quantize(_CENTS, rounding=ROUND_HALF_UP)
    return int(quantized * MINOR_UNITS_PER_MAJOR)


def to_major(amount_minor):
    """1234 -> Decimal("12.34")."""
    return (Decimal(amount_minor) / MINOR_UNITS_PER_MAJOR).quantize(_CENTS)
