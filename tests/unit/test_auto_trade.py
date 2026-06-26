"""Unit tests for the autonomous paper-trade conviction gate (pure, no I/O).

``should_auto_trade`` is only the FIRST gate. Even a ``trade=True`` here still has
to clear the deterministic risk engine in ExecutionService before any paper order
is placed — that path is covered by the execution/safety integration tests.
"""

from __future__ import annotations

from decimal import Decimal
from types import SimpleNamespace

from optionpilot.services.analysis import AnalysisOutput, should_auto_trade
from trading_domain.enums import RecommendedAction

_BAR = {"min_catalyst": 90, "min_confidence": Decimal("0.80")}  # the strict "very confident" bar


def _output(
    action: RecommendedAction,
    *,
    contract: str | None = "AAPL260101C00200000",
    catalyst: int = 95,
    confidence: str | None = "0.85",
    source_type: str = "AI_DISCOVERED",
    agreement: int = 10,
) -> AnalysisOutput:
    rec = SimpleNamespace(
        contract_symbol=contract,
        catalyst_score=catalyst,
        confidence=Decimal(confidence) if confidence is not None else None,
        model_agreement_score=agreement,
    )
    signal = SimpleNamespace(source_type=source_type)
    return AnalysisOutput(signal=signal, recommendation=rec, action=action, rejected_contracts=[])


def test_high_conviction_news_led_trades() -> None:
    assert should_auto_trade(_output(RecommendedAction.BUY_CALL), **_BAR).trade is True
    assert should_auto_trade(_output(RecommendedAction.BUY_PUT), **_BAR).trade is True


def test_watch_and_no_trade_actions_never_trade() -> None:
    for action in (RecommendedAction.WATCH, RecommendedAction.NO_TRADE):
        assert should_auto_trade(_output(action), **_BAR).trade is False


def test_missing_contract_does_not_trade() -> None:
    d = should_auto_trade(_output(RecommendedAction.BUY_PUT, contract=None), **_BAR)
    assert d.trade is False and "contract" in d.reason


def test_low_catalyst_does_not_trade() -> None:
    d = should_auto_trade(_output(RecommendedAction.BUY_CALL, catalyst=70), **_BAR)
    assert d.trade is False and "catalyst" in d.reason


def test_low_confidence_does_not_trade() -> None:
    d = should_auto_trade(_output(RecommendedAction.BUY_CALL, confidence="0.40"), **_BAR)
    assert d.trade is False and "confidence" in d.reason


def test_momentum_only_blocked_when_news_required() -> None:
    d = should_auto_trade(_output(RecommendedAction.BUY_CALL, source_type="MANUAL_TEST"), **_BAR)
    assert d.trade is False and "news" in d.reason


def test_momentum_allowed_when_news_not_required() -> None:
    d = should_auto_trade(
        _output(RecommendedAction.BUY_CALL, source_type="MANUAL_TEST", agreement=10),
        require_news_led=False,
        **_BAR,
    )
    assert d.trade is True


def test_blocked_when_models_disagree() -> None:
    # Strong news + confidence, but the price model only partially agrees -> no trade.
    d = should_auto_trade(_output(RecommendedAction.BUY_CALL, agreement=5), **_BAR)
    assert d.trade is False and "agree" in d.reason


def test_agreement_can_be_disabled() -> None:
    d = should_auto_trade(
        _output(RecommendedAction.BUY_CALL, agreement=0), require_agreement=False, **_BAR
    )
    assert d.trade is True


def test_borderline_catalyst_90_trades_but_89_does_not() -> None:
    assert should_auto_trade(_output(RecommendedAction.BUY_CALL, catalyst=90), **_BAR).trade is True
    assert (
        should_auto_trade(_output(RecommendedAction.BUY_CALL, catalyst=89), **_BAR).trade is False
    )
