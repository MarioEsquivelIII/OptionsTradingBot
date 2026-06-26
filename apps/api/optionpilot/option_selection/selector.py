"""Option selection engine (spec §12).

Given an approved directional signal and an option chain, filter to supported,
liquid, appropriately-dated contracts, rank the survivors, and return the best
candidate together with the *rejected* contracts and the reason each was
dropped (so rejections are transparent and auditable).

The engine never forces a call/put: a NEUTRAL signal, or a chain with no
acceptable contract, yields WATCH or NO_TRADE.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from trading_domain.enums import OptionType, RecommendedAction, SignalDirection
from trading_domain.money import CONTRACT_MULTIPLIER, quantize_money

from ..market_data.models import OptionContract


@dataclass(frozen=True)
class SelectionConfig:
    # Broad hard bounds; the *target* expiry within them is chosen dynamically per
    # setup (see _target_dte) — short for imminent catalysts, longer for slow theses.
    min_dte: int = 5
    max_dte: int = 120
    event_buffer_days: int = 10  # room to leave after a known catalyst date
    default_target_dte: int = 30  # fallback when there's no catalyst or horizon
    min_delta: Decimal = Decimal("0.35")
    max_delta: Decimal = Decimal("0.70")
    preferred_delta: Decimal = Decimal("0.50")
    max_bid_ask_spread_pct: Decimal = Decimal("0.15")
    min_open_interest: int = 100
    min_volume: int = 10
    # Expected move must exceed premium by this factor to justify the trade.
    min_expected_move_to_cost_ratio: Decimal = Decimal("1.2")


@dataclass(frozen=True)
class RejectedContract:
    option_symbol: str
    reason: str


@dataclass(frozen=True)
class SelectedContract:
    contract: OptionContract
    breakeven: Decimal
    max_loss_per_contract: Decimal
    score: Decimal


@dataclass
class SelectionResult:
    action: RecommendedAction
    selected: SelectedContract | None
    rejected: list[RejectedContract] = field(default_factory=list)
    rationale: list[str] = field(default_factory=list)


def _target_type(direction: SignalDirection) -> OptionType | None:
    if direction == SignalDirection.BULLISH:
        return OptionType.CALL
    if direction == SignalDirection.BEARISH:
        return OptionType.PUT
    return None


def _breakeven(contract: OptionContract, premium: Decimal) -> Decimal:
    if contract.option_type == OptionType.CALL:
        return quantize_money(contract.strike + premium)
    return quantize_money(contract.strike - premium)


def _target_dte(
    as_of: date, catalyst_date: date | None, horizon_days: int | None, cfg: SelectionConfig
) -> int:
    """Dynamic expiry target (days). A near-term catalyst pulls the expiry short —
    just past the event — so we're not paying for time we don't need; absent a dated
    catalyst it tracks the thesis horizon. Clamped to [min_dte, max_dte]."""
    if catalyst_date is not None:
        target = max((catalyst_date - as_of).days, 0) + cfg.event_buffer_days
    elif horizon_days:
        target = int(horizon_days)
    else:
        target = cfg.default_target_dte
    return max(cfg.min_dte, min(target, cfg.max_dte))


def select_contract(
    *,
    direction: SignalDirection,
    chain: list[OptionContract],
    as_of: date,
    config: SelectionConfig | None = None,
    expected_move_pct: Decimal | None = None,
    catalyst_date: date | None = None,
    underlying_price: Decimal | None = None,
    horizon_days: int | None = None,
) -> SelectionResult:
    cfg = config or SelectionConfig()
    target = _target_type(direction)
    if target is None:
        return SelectionResult(
            action=RecommendedAction.WATCH,
            selected=None,
            rationale=["Direction is neutral/unclear; watching rather than trading"],
        )

    target_dte = _target_dte(as_of, catalyst_date, horizon_days, cfg)
    rejected: list[RejectedContract] = []
    candidates: list[SelectedContract] = []

    for c in chain:
        if c.option_type != target:
            continue
        dte = c.dte(as_of)
        premium = c.midpoint

        if not (cfg.min_dte <= dte <= cfg.max_dte):
            rejected.append(RejectedContract(c.option_symbol, f"DTE {dte} outside range"))
            continue
        if catalyst_date is not None and c.expiration < catalyst_date:
            rejected.append(RejectedContract(c.option_symbol, "expires before catalyst"))
            continue
        if c.delta is not None:
            abs_delta = c.delta.copy_abs()
            if not (cfg.min_delta <= abs_delta <= cfg.max_delta):
                rejected.append(
                    RejectedContract(c.option_symbol, f"delta {abs_delta} outside range")
                )
                continue
        spread = c.relative_spread
        if spread is None or spread > cfg.max_bid_ask_spread_pct:
            rejected.append(RejectedContract(c.option_symbol, f"spread {spread} too wide"))
            continue
        if (c.open_interest or 0) < cfg.min_open_interest:
            rejected.append(RejectedContract(c.option_symbol, "open interest too low"))
            continue
        if (c.volume or 0) < cfg.min_volume:
            rejected.append(RejectedContract(c.option_symbol, "volume too low"))
            continue

        # Expected-move vs cost: estimate intrinsic gain if the move is realised.
        if expected_move_pct is not None and underlying_price is not None and premium > 0:
            move = underlying_price * expected_move_pct.copy_abs()
            if target == OptionType.CALL:
                target_price = underlying_price + move
                intrinsic_gain = max(target_price - c.strike, Decimal("0"))
            else:
                target_price = underlying_price - move
                intrinsic_gain = max(c.strike - target_price, Decimal("0"))
            if intrinsic_gain < premium * cfg.min_expected_move_to_cost_ratio:
                rejected.append(
                    RejectedContract(c.option_symbol, "expected move does not justify premium")
                )
                continue

        # Score: closeness to preferred delta (primary), tighter spread, more OI.
        delta_pen = (
            (c.delta.copy_abs() - cfg.preferred_delta).copy_abs()
            if c.delta is not None
            else Decimal("1")
        )
        oi_bonus = min(Decimal(c.open_interest or 0) / Decimal(5000), Decimal("1"))
        # Prefer contracts whose expiry is closest to the dynamic target DTE.
        dte_pen = Decimal(abs(dte - target_dte)) / Decimal(max(target_dte, 1))
        score = (
            Decimal("1")
            - delta_pen
            - (spread * Decimal("2"))
            + (oi_bonus * Decimal("0.2"))
            - (dte_pen * Decimal("0.5"))
        )
        candidates.append(
            SelectedContract(
                contract=c,
                breakeven=_breakeven(c, premium),
                max_loss_per_contract=quantize_money(premium * CONTRACT_MULTIPLIER),
                score=quantize_money(score),
            )
        )

    if not candidates:
        return SelectionResult(
            action=RecommendedAction.NO_TRADE,
            selected=None,
            rejected=rejected,
            rationale=["No contract passed liquidity/DTE/delta/expected-move filters"],
        )

    best = max(candidates, key=lambda sc: sc.score)
    action = RecommendedAction.BUY_CALL if target == OptionType.CALL else RecommendedAction.BUY_PUT
    return SelectionResult(
        action=action,
        selected=best,
        rejected=rejected,
        rationale=[
            f"Selected {best.contract.option_symbol} (delta {best.contract.delta}, "
            f"DTE {best.contract.dte(as_of)} vs target {target_dte}"
            f"{' — event-driven' if catalyst_date else ''}, breakeven {best.breakeven}, "
            f"max loss/contract {best.max_loss_per_contract})"
        ],
    )
