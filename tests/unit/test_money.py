"""Unit tests for the Decimal money utilities."""

from __future__ import annotations

from decimal import Decimal

import pytest

from trading_domain.money import (
    CONTRACT_MULTIPLIER,
    contract_cost,
    pct,
    quantize_money,
    quantize_ratio,
    safe_div,
    to_decimal,
)


def test_to_decimal_routes_float_through_str() -> None:
    # 0.1 cannot be represented exactly in binary float; via str we keep intent.
    assert to_decimal(0.1) == Decimal("0.1")


def test_to_decimal_rejects_none() -> None:
    with pytest.raises(ValueError):
        to_decimal(None)  # type: ignore[arg-type]


def test_quantize_money_half_up() -> None:
    assert quantize_money("2.345") == Decimal("2.35")
    assert quantize_money("2.344") == Decimal("2.34")


def test_contract_multiplier_is_100() -> None:
    assert Decimal("100") == CONTRACT_MULTIPLIER


def test_contract_cost_premium_times_100() -> None:
    # $2.35 premium, 1 contract -> $235.00
    assert contract_cost("2.35", 1) == Decimal("235.00")
    # $2.35 premium, 3 contracts -> $705.00
    assert contract_cost("2.35", 3) == Decimal("705.00")


def test_safe_div_zero_denominator_returns_none() -> None:
    assert safe_div(5, 0) is None
    assert safe_div(5, 2) == Decimal("2.5")


def test_pct_handles_zero_whole() -> None:
    assert pct(1, 0) is None
    assert pct(1, 4) == Decimal("0.25")


def test_quantize_ratio_four_places() -> None:
    assert quantize_ratio("0.123456") == Decimal("0.1235")
