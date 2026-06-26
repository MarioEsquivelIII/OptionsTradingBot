"""Learning foundation: record + evaluate opportunity outcomes.

The bot does not (yet) learn — it scores every setup with a fixed, explainable
model. To *enable* learning we first need labelled data: for every actionable
recommendation (traded or not) we store the entry reference + features, then a
periodic job re-prices the underlying and records how the predicted direction
actually played out. The accumulated dataset is what an explainable model can
later train on. This module is analytics-only; it never touches execution.

The headline label is the **directional move of the underlying** over the
horizon (did the stock move the way we predicted, and how far). That is the
cleanest, cheapest measure of signal quality; option-level P&L is noisier on the
free/indicative feed and can be layered on later from ``entry_option_price``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from trading_domain.enums import RecommendedAction

from ..db.models import RecommendationOutcome
from .analysis import AnalysisOutput

_RATIO_Q = Decimal("0.000001")  # RATIO column is Numeric(12, 6)

_DIRECTION_SIGN = {"BULLISH": Decimal("1"), "BEARISH": Decimal("-1")}


def _q(value: Decimal) -> Decimal:
    return value.quantize(_RATIO_Q)


@dataclass(frozen=True)
class DirectionalOutcome:
    underlying_return_pct: Decimal
    directional_return_pct: Decimal
    direction_correct: bool


def compute_directional_outcome(
    entry_price: Decimal | None, latest_price: Decimal | None, direction: str
) -> DirectionalOutcome:
    """Pure: realised underlying return + return *in the predicted direction*.

    ``directional_return_pct`` is positive when the trade thesis was right (the
    underlying rose for a bullish call / fell for a bearish put). NEUTRAL or a
    missing/invalid entry price yields a zeroed, incorrect outcome.
    """
    zero = Decimal("0")
    if entry_price is None or latest_price is None or Decimal(entry_price) <= 0:
        return DirectionalOutcome(zero, zero, False)
    raw = (Decimal(latest_price) - Decimal(entry_price)) / Decimal(entry_price)
    directional = raw * _DIRECTION_SIGN.get((direction or "").upper(), zero)
    return DirectionalOutcome(_q(raw), _q(directional), directional > 0)


async def record_opportunity(
    session,
    output: AnalysisOutput,
    *,
    underlying_price,
    was_traded: bool,
    now: datetime,
) -> RecommendationOutcome | None:
    """Persist one actionable opportunity (traded or not) as a learning row.

    Returns ``None`` for non-actionable recommendations (WATCH / NO_TRADE / no
    contract) — there is no hypothetical trade to evaluate for those.
    """
    rec = output.recommendation
    sig = output.signal
    if output.action not in (RecommendedAction.BUY_CALL, RecommendedAction.BUY_PUT):
        return None
    if not rec.contract_symbol:
        return None

    horizon_days = int(sig.expected_time_horizon_days or 20)
    horizon_date = now.date() + timedelta(days=horizon_days)
    if rec.suggested_expiration and horizon_date > rec.suggested_expiration:
        horizon_date = rec.suggested_expiration

    row = RecommendationOutcome(
        recommendation_id=rec.id,
        signal_id=sig.id,
        user_id=sig.user_id,
        ticker=sig.ticker,
        action=output.action.value,
        direction=sig.direction,
        catalyst_score=rec.catalyst_score,
        confidence=rec.confidence,
        expected_move_pct=sig.expected_move_percentage,
        was_traded=was_traded,
        contract_symbol=rec.contract_symbol,
        expiration_date=rec.suggested_expiration,
        entry_at=now,
        horizon_date=horizon_date,
        entry_underlying_price=(
            Decimal(str(underlying_price)) if underlying_price is not None else None
        ),
        entry_option_price=rec.maximum_entry_price,
        status="OPEN",
    )
    session.add(row)
    await session.flush()
    return row
