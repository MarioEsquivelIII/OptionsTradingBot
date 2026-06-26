"""Unit tests for the learning foundation's outcome math (pure, no I/O).

``compute_directional_outcome`` turns an entry/latest underlying price + the
predicted direction into the label the dataset learns from: was the thesis right,
and by how much in the predicted direction.
"""

from __future__ import annotations

from decimal import Decimal

from optionpilot.services.learning import compute_directional_outcome


def test_bullish_up_is_correct() -> None:
    o = compute_directional_outcome(Decimal("100"), Decimal("110"), "BULLISH")
    assert o.underlying_return_pct == Decimal("0.100000")
    assert o.directional_return_pct == Decimal("0.100000")
    assert o.direction_correct is True


def test_bullish_down_is_wrong() -> None:
    o = compute_directional_outcome(Decimal("100"), Decimal("90"), "BULLISH")
    assert o.directional_return_pct == Decimal("-0.100000")
    assert o.direction_correct is False


def test_bearish_down_is_correct() -> None:
    # A put thesis is RIGHT when the stock falls: directional return is positive.
    o = compute_directional_outcome(Decimal("100"), Decimal("90"), "BEARISH")
    assert o.underlying_return_pct == Decimal("-0.100000")
    assert o.directional_return_pct == Decimal("0.100000")
    assert o.direction_correct is True


def test_bearish_up_is_wrong() -> None:
    o = compute_directional_outcome(Decimal("100"), Decimal("110"), "BEARISH")
    assert o.directional_return_pct == Decimal("-0.100000")
    assert o.direction_correct is False


def test_neutral_is_never_correct() -> None:
    o = compute_directional_outcome(Decimal("100"), Decimal("110"), "NEUTRAL")
    assert o.directional_return_pct == Decimal("0.000000")
    assert o.direction_correct is False


def test_invalid_entry_is_safe() -> None:
    assert compute_directional_outcome(None, Decimal("110"), "BULLISH").direction_correct is False
    assert (
        compute_directional_outcome(Decimal("0"), Decimal("110"), "BULLISH").direction_correct
        is False
    )
