"""OCC option-symbol encode/parse helpers.

Format: ``ROOT + YYMMDD + {C|P} + strike*1000 (8 digits)``.
Example: ``AAPL  260717C00190000`` → AAPL, 2026-07-17, Call, strike 190.000.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from trading_domain.enums import OptionType


@dataclass(frozen=True)
class ParsedOption:
    underlying: str
    expiration: date
    option_type: OptionType
    strike: Decimal


def build_occ_symbol(
    underlying: str, expiration: date, option_type: OptionType, strike: Decimal
) -> str:
    yy = expiration.strftime("%y%m%d")
    cp = "C" if option_type == OptionType.CALL else "P"
    strike_int = int((strike * Decimal(1000)).to_integral_value())
    return f"{underlying.upper()}{yy}{cp}{strike_int:08d}"


def parse_occ_symbol(symbol: str) -> ParsedOption:
    if len(symbol) < 16:
        raise ValueError(f"Not an OCC option symbol: {symbol!r}")
    tail = symbol[-15:]
    root = symbol[:-15]
    yymmdd = tail[:6]
    cp = tail[6]
    strike_part = tail[7:]
    expiration = date(2000 + int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6]))
    option_type = OptionType.CALL if cp == "C" else OptionType.PUT
    strike = Decimal(int(strike_part)) / Decimal(1000)
    return ParsedOption(root, expiration, option_type, strike)
