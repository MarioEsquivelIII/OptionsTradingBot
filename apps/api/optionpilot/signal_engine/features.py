"""Deterministic feature computation (spec §11).

Features are computed from historical bars + the current option/IV context. No
future data is used (chronological by construction). These feed the explainable
baseline model — direction is decided by statistics, never by an LLM.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal

from ..market_data.models import Bar


@dataclass(frozen=True)
class FeatureSet:
    return_1d: float
    return_5d: float
    return_20d: float
    return_60d: float
    realized_vol_20d: float
    rsi_14: float
    price_vs_sma20: float
    relative_volume: float
    implied_volatility: float | None = None
    extras: dict[str, float] = field(default_factory=dict)

    def as_dict(self) -> dict[str, float]:
        d = {
            "return_1d": self.return_1d,
            "return_5d": self.return_5d,
            "return_20d": self.return_20d,
            "return_60d": self.return_60d,
            "realized_vol_20d": self.realized_vol_20d,
            "rsi_14": self.rsi_14,
            "price_vs_sma20": self.price_vs_sma20,
            "relative_volume": self.relative_volume,
        }
        if self.implied_volatility is not None:
            d["implied_volatility"] = self.implied_volatility
        return d


def _pct_return(closes: list[float], lookback: int) -> float:
    if len(closes) <= lookback or closes[-1 - lookback] == 0:
        return 0.0
    return closes[-1] / closes[-1 - lookback] - 1.0


def _rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) <= period:
        return 50.0
    gains, losses = 0.0, 0.0
    for i in range(-period, 0):
        change = closes[i] - closes[i - 1]
        if change >= 0:
            gains += change
        else:
            losses -= change
    if gains == 0 and losses == 0:
        return 50.0  # no movement -> neutral (avoids flat data reading as overbought)
    if losses == 0:
        return 100.0
    rs = (gains / period) / (losses / period)
    return 100.0 - (100.0 / (1.0 + rs))


def _realized_vol(closes: list[float], window: int = 20) -> float:
    if len(closes) <= window:
        return 0.0
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(-window + 1, 0) if closes[i - 1] > 0]
    if len(rets) < 2:
        return 0.0
    mean = sum(rets) / len(rets)
    var = sum((r - mean) ** 2 for r in rets) / (len(rets) - 1)
    return math.sqrt(var) * math.sqrt(252)  # annualised


def build_features(bars: list[Bar], implied_volatility: Decimal | None = None) -> FeatureSet:
    closes = [float(b.close) for b in bars]
    volumes = [float(b.volume) for b in bars]
    if not closes:
        return FeatureSet(0, 0, 0, 0, 0, 50, 0, 1.0, None)

    sma20 = sum(closes[-20:]) / min(len(closes), 20)
    avg_vol = sum(volumes[-20:]) / max(1, min(len(volumes), 20))
    rel_vol = (volumes[-1] / avg_vol) if avg_vol > 0 else 1.0

    return FeatureSet(
        return_1d=_pct_return(closes, 1),
        return_5d=_pct_return(closes, 5),
        return_20d=_pct_return(closes, 20),
        return_60d=_pct_return(closes, 60),
        realized_vol_20d=_realized_vol(closes),
        rsi_14=_rsi(closes),
        price_vs_sma20=(closes[-1] / sma20 - 1.0) if sma20 > 0 else 0.0,
        relative_volume=rel_vol,
        implied_volatility=float(implied_volatility) if implied_volatility is not None else None,
    )
