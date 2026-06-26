"""Unit tests for catalyst scoring, source verification, and promotion gates."""

from __future__ import annotations

from decimal import Decimal

from optionpilot.news_intelligence import (
    CatalystThresholds,
    DirectionalClarity,
    MaterialityLevel,
    ModelAgreement,
    OptionsLiquiditySignal,
    SourceSignal,
    compute_catalyst_score,
    verify_sources,
)
from optionpilot.promotion import (
    PromotionInputs,
    bootstrap_mean_ci,
    evaluate_paper_to_shadow,
    monte_carlo,
)
from trading_domain.enums import SourceTier, TradingMode, VerificationStatus


def _good_options() -> OptionsLiquiditySignal:
    return OptionsLiquiditySignal(
        relative_spread=Decimal("0.04"),
        volume=200,
        open_interest=1000,
        expiration_after_catalyst=True,
        has_tradable_contract=True,
    )


# --- catalyst scoring ------------------------------------------------------
def test_strong_catalyst_scores_high_and_passes_paper() -> None:
    score = compute_catalyst_score(
        sources=[
            SourceSignal(SourceTier.TIER_1, is_primary=True, independent=False),
            SourceSignal(SourceTier.TIER_2, is_primary=False, independent=True),
        ],
        materiality=MaterialityLevel.TRANSFORMATIVE,
        directional=DirectionalClarity.CLEAR,
        hours_since_public=5,
        price_reaction_pct=Decimal("0.01"),
        options=_good_options(),
        model_agreement=ModelAgreement.FULL,
    )
    assert score.evidence == 25
    assert score.total == 100
    assert score.passes(CatalystThresholds.paper())
    assert score.passes(CatalystThresholds.live())


def test_rumor_only_fails_evidence_floor() -> None:
    score = compute_catalyst_score(
        sources=[SourceSignal(SourceTier.TIER_4, is_primary=False, independent=False)],
        materiality=MaterialityLevel.MEANINGFUL,
        directional=DirectionalClarity.CLEAR,
        hours_since_public=2,
        price_reaction_pct=Decimal("0.01"),
        options=_good_options(),
        model_agreement=ModelAgreement.FULL,
    )
    assert score.evidence == 0
    assert not score.passes(CatalystThresholds.paper())
    assert "evidence" in " ".join(score.failed_requirements(CatalystThresholds.paper()))


def test_no_tradable_contract_zeros_options_quality() -> None:
    score = compute_catalyst_score(
        sources=[SourceSignal(SourceTier.TIER_1, is_primary=True, independent=False)],
        materiality=MaterialityLevel.MODERATE,
        directional=DirectionalClarity.LIKELY,
        hours_since_public=2,
        price_reaction_pct=Decimal("0.01"),
        options=OptionsLiquiditySignal(None, 0, 0, False, False),
        model_agreement=ModelAgreement.PARTIAL,
    )
    assert score.options_quality == 0


# --- verification rule -----------------------------------------------------
def test_tier1_plus_tier2_is_tradable() -> None:
    result = verify_sources(
        [
            SourceSignal(SourceTier.TIER_1, is_primary=True, independent=False),
            SourceSignal(SourceTier.TIER_2, is_primary=False, independent=True),
        ]
    )
    assert result.is_tradable is True
    assert result.status == VerificationStatus.VERIFIED


def test_two_independent_tier2_is_tradable() -> None:
    result = verify_sources(
        [
            SourceSignal(SourceTier.TIER_2, is_primary=False, independent=True),
            SourceSignal(SourceTier.TIER_2, is_primary=False, independent=True),
        ]
    )
    assert result.is_tradable is True


def test_tier4_only_not_tradable() -> None:
    result = verify_sources([SourceSignal(SourceTier.TIER_4, is_primary=False, independent=False)])
    assert result.is_tradable is False


# --- promotion gates -------------------------------------------------------
def _passing_inputs() -> PromotionInputs:
    return PromotionInputs(
        source_mode=TradingMode.PAPER,
        target_mode=TradingMode.SHADOW,
        completed_trade_count=250,
        testing_duration_days=200,
        trades_per_strategy={"LONG_CALL": 130, "LONG_PUT": 120},
        net_pnl=Decimal("12000"),
        profit_factor=Decimal("1.60"),
        r_expectancy=Decimal("0.25"),
        max_drawdown=Decimal("-0.08"),
        recent_month_profitable=[True, True, True, True, False],
        single_trade_profit_share=Decimal("0.10"),
        single_ticker_profit_share=Decimal("0.20"),
        market_regime_count=3,
        expiration_failures=0,
        duplicate_order_incidents=0,
        unauthorized_strategy_incidents=0,
        stale_quote_executions=0,
        risk_limit_bypasses=0,
        days_without_critical_incident=90,
        r_multiples=[0.4, -0.5, 1.2, 0.3, 0.8, -0.4, 0.6, 0.5, 0.9, -0.3] * 6,
    )


def test_promotion_passes_when_all_gates_met() -> None:
    ev = evaluate_paper_to_shadow(_passing_inputs())
    assert ev.passed is True
    assert ev.failed_rules == []
    assert ev.status_label == "ELIGIBLE"


def test_single_failed_critical_rule_locks_promotion() -> None:
    inp = _passing_inputs()
    bad = PromotionInputs(**{**inp.__dict__, "max_drawdown": Decimal("-0.15")})
    ev = evaluate_paper_to_shadow(bad)
    assert ev.passed is False
    assert "max_drawdown" in ev.failed_rules
    assert ev.status_label == "LOCKED"


def test_insufficient_trades_locks_promotion() -> None:
    inp = _passing_inputs()
    bad = PromotionInputs(**{**inp.__dict__, "completed_trade_count": 50})
    ev = evaluate_paper_to_shadow(bad)
    assert ev.passed is False
    assert "completed_trades" in ev.failed_rules


def test_stale_quote_execution_blocks_promotion() -> None:
    inp = _passing_inputs()
    bad = PromotionInputs(**{**inp.__dict__, "stale_quote_executions": 1})
    ev = evaluate_paper_to_shadow(bad)
    assert ev.passed is False
    assert "stale_quote_exec" in ev.failed_rules


# --- statistics ------------------------------------------------------------
def test_bootstrap_ci_is_deterministic_with_seed() -> None:
    samples = [0.4, -0.5, 1.2, 0.3, 0.8, -0.4, 0.6]
    a = bootstrap_mean_ci(samples, seed=42)
    b = bootstrap_mean_ci(samples, seed=42)
    assert a.low == b.low and a.high == b.high
    assert a.low <= a.point <= a.high


def test_monte_carlo_runs_and_bounds_risk_of_ruin() -> None:
    result = monte_carlo([0.5, -0.4, 0.8, -0.3, 0.6] * 10, n_sims=500, seed=7)
    assert 0.0 <= result.risk_of_ruin <= 1.0
    assert result.median_max_drawdown <= 0.0
