"""Money helpers. All persisted money values are integer copper.

1 gold = 100 silver = 10_000 copper.
Intermediate math uses Decimal; results are rounded half-up to whole copper.
"""

from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

COPPER_PER_SILVER = 100
COPPER_PER_GOLD = 10_000


def to_decimal(value: int | float | str | Decimal) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, float):
        # go through str to avoid binary float artefacts (0.1 -> 0.1000000000000000055)
        return Decimal(str(value))
    try:
        return Decimal(value)
    except InvalidOperation as exc:  # pragma: no cover - defensive
        raise ValueError(f"invalid numeric value: {value!r}") from exc


def round_copper(value: Decimal | int | float) -> int:
    """Round a copper amount to an integer, half-up (away from zero for .5)."""
    d = to_decimal(value)
    return int(d.quantize(Decimal(1), rounding=ROUND_HALF_UP))


def gsc_to_copper(gold: int | float | Decimal = 0, silver: int | float | Decimal = 0, copper: int | float | Decimal = 0) -> int:
    total = to_decimal(gold) * COPPER_PER_GOLD + to_decimal(silver) * COPPER_PER_SILVER + to_decimal(copper)
    return round_copper(total)


def gold_to_copper(gold: int | float | str | Decimal) -> int:
    return round_copper(to_decimal(gold) * COPPER_PER_GOLD)


def copper_to_gold(copper: int) -> Decimal:
    return Decimal(copper) / COPPER_PER_GOLD


def split_copper(copper: int) -> tuple[int, int, int]:
    """Return (gold, silver, copper) for display; the sign is applied to the largest non-zero unit."""
    sign = -1 if copper < 0 else 1
    c = abs(copper)
    g, rem = divmod(c, COPPER_PER_GOLD)
    s, cc = divmod(rem, COPPER_PER_SILVER)
    if g:
        return sign * g, s, cc
    if s:
        return 0, sign * s, cc
    return 0, 0, sign * cc


def format_copper(copper: int | None) -> str:
    if copper is None:
        return "—"
    g, s, c = split_copper(copper)
    neg = copper < 0
    parts = []
    if g:
        parts.append(f"{abs(g):,}g")
    if g or s:
        parts.append(f"{abs(s)}s")
    parts.append(f"{abs(c)}c")
    return ("-" if neg else "") + " ".join(parts)


def apply_fee(gross: Decimal | int, fee_pct: Decimal | float) -> Decimal:
    """Net amount after an auction-house cut expressed in percent (e.g. 5 for 5%)."""
    fee = to_decimal(fee_pct)
    return to_decimal(gross) * (Decimal(100) - fee) / Decimal(100)
