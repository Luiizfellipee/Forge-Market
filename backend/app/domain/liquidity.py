"""Liquidity indicator (0–100). A heuristic, NOT a statistical estimate – documented in ARCHITECTURE.md.

    score = round(100 × (0.40·V + 0.20·S + 0.20·R + 0.20·C))

V – volume:      min(1, log10(1 + vol24) / log10(1 + 100))   → 100+ units sold/24h saturates
S – supply:      1 / (1 + (listed / max(vol24, 1)) / 2)       → days of supply on the AH (2 days ≈ 0.5)
R – recency:     1 if last sale ≤ 6 h ago, else exp(-(h - 6) / 48); 0 if never sold on record
C – confidence:  (flowHours / 24) × (1.0 commodity | 0.6 non-commodity, whose sales are estimates)

Unknown inputs (``None``) contribute 0 to their component – they are never treated as good news.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class LiquidityInput:
    vol24: int | None
    listed: int | None
    last_sold_t: int | None  # ms
    flow_hours: int | None
    is_commodity: bool
    now_ms: int


def liquidity_components(x: LiquidityInput) -> dict[str, float]:
    v = 0.0
    if x.vol24 is not None and x.vol24 > 0:
        v = min(1.0, math.log10(1 + x.vol24) / math.log10(101))
    s = 0.0
    if x.listed is not None and x.vol24 is not None:
        days_supply = x.listed / max(x.vol24, 1)
        s = 1.0 / (1.0 + days_supply / 2.0)
    r = 0.0
    if x.last_sold_t is not None:
        hours = max(0.0, (x.now_ms - x.last_sold_t) / 3_600_000)
        r = 1.0 if hours <= 6 else math.exp(-(hours - 6) / 48)
    c = 0.0
    if x.flow_hours is not None:
        c = max(0.0, min(1.0, x.flow_hours / 24)) * (1.0 if x.is_commodity else 0.6)
    return {"volume": v, "supply": s, "recency": r, "confidence": c}


def liquidity_score(x: LiquidityInput) -> int:
    comp = liquidity_components(x)
    score = 0.40 * comp["volume"] + 0.20 * comp["supply"] + 0.20 * comp["recency"] + 0.20 * comp["confidence"]
    return int(round(100 * score))


def liquidity_label(score: int | None) -> str:
    if score is None:
        return "Sem dados"
    if score >= 70:
        return "Alta"
    if score >= 40:
        return "Média"
    if score >= 15:
        return "Baixa"
    return "Muito baixa"
