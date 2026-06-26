"""Explainable baseline signal model (spec §11).

A transparent, deterministic linear model over momentum/trend features that
outputs a directional probability, a confidence, an expected move and a horizon —
plus the per-feature contributions so every prediction is explainable. This is a
*frozen* model: it does not retrain itself during operation (spec §11).

It is intentionally simple (no overfitting, no indicator overload). It can be
swapped for a registered scikit-learn/XGBoost CHAMPION later via the model
registry; every signal records the responsible ``model_version_id``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from decimal import Decimal

from trading_domain.enums import SignalDirection

from .features import FeatureSet

#: Identifier for the seeded baseline CHAMPION model. Every signal references the
#: exact model version responsible for it.
BASELINE_MODEL_NAME = "baseline-momentum"
BASELINE_MODEL_VERSION = "0.1.0"

# Transparent, hand-set weights (a logistic over standardised-ish features).
_WEIGHTS: dict[str, float] = {
    "return_5d": 6.0,
    "return_20d": 3.0,
    "price_vs_sma20": 8.0,
    "rsi_centered": 0.02,  # (rsi-50)
    "return_1d": 2.0,
}
_BIAS = 0.0


@dataclass(frozen=True)
class SignalPrediction:
    direction: SignalDirection
    probability_up: float
    confidence: float
    expected_move_pct: Decimal
    horizon_days: int
    contributions: dict[str, float]
    model_name: str = BASELINE_MODEL_NAME
    model_version: str = BASELINE_MODEL_VERSION


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-max(min(x, 30.0), -30.0)))


def predict(
    features: FeatureSet,
    *,
    bullish_threshold: float = 0.55,
    bearish_threshold: float = 0.45,
    horizon_days: int = 20,
) -> SignalPrediction:
    f = features.as_dict()
    contributions: dict[str, float] = {
        "return_5d": _WEIGHTS["return_5d"] * f.get("return_5d", 0.0),
        "return_20d": _WEIGHTS["return_20d"] * f.get("return_20d", 0.0),
        "price_vs_sma20": _WEIGHTS["price_vs_sma20"] * f.get("price_vs_sma20", 0.0),
        "rsi_centered": _WEIGHTS["rsi_centered"] * (f.get("rsi_14", 50.0) - 50.0),
        "return_1d": _WEIGHTS["return_1d"] * f.get("return_1d", 0.0),
    }
    logit = _BIAS + sum(contributions.values())
    p_up = _sigmoid(logit)

    if p_up >= bullish_threshold:
        direction = SignalDirection.BULLISH
    elif p_up <= bearish_threshold:
        direction = SignalDirection.BEARISH
    else:
        direction = SignalDirection.NEUTRAL

    confidence = min(abs(p_up - 0.5) * 2.0, 1.0)
    # Expected move scales with realised vol over the horizon (sqrt-time).
    rv = features.realized_vol_20d
    expected_move = rv * math.sqrt(horizon_days / 252.0)
    return SignalPrediction(
        direction=direction,
        probability_up=round(p_up, 4),
        confidence=round(confidence, 4),
        expected_move_pct=Decimal(str(round(expected_move, 4))),
        horizon_days=horizon_days,
        contributions={k: round(v, 5) for k, v in contributions.items()},
    )


def blend_with_thesis(prediction: SignalPrediction, requested_direction: str) -> SignalPrediction:
    """Combine the model output with a user's explicit directional thesis.

    A user BULLISH/BEARISH request sets the traded direction, but the model's
    confidence is retained (and halved when it disagrees, so a contradicted
    thesis trades smaller / is more likely to WATCH). AI_DECIDES defers fully to
    the model.
    """
    req = requested_direction.upper()
    if req == "AI_DECIDES":
        return prediction
    desired = SignalDirection.BULLISH if req == "BULLISH" else SignalDirection.BEARISH
    agrees = desired == prediction.direction
    confidence = prediction.confidence if agrees else prediction.confidence * 0.5
    return SignalPrediction(
        direction=desired,
        probability_up=prediction.probability_up,
        confidence=round(confidence, 4),
        expected_move_pct=prediction.expected_move_pct,
        horizon_days=prediction.horizon_days,
        contributions=prediction.contributions,
    )
