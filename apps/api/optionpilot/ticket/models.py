"""Trade-ticket data model (spec §14).

A trade ticket is the ONLY artifact a restricted execution service will act on
for a live order. It is cryptographically signed, short-lived, single-use, and
bound to one exact contract / quantity / maximum price. The model below is the
signable payload; signing/verification lives in :mod:`optionpilot.ticket.signer`.
"""

from __future__ import annotations

import json
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from trading_domain.enums import BrokerName, OrderSide, PositionEffect


def _json_default(value: object) -> str:
    if isinstance(value, Decimal | UUID | datetime):
        return str(value)
    raise TypeError(f"Cannot serialise {type(value)!r}")  # pragma: no cover


class TradeTicketPayload(BaseModel):
    """The signed content of a trade ticket. Immutable once created."""

    model_config = ConfigDict(frozen=True)

    ticket_id: UUID
    user_id: UUID
    recommendation_id: UUID
    trade_cycle_id: UUID
    broker: BrokerName
    account_reference: str
    option_symbol: str
    side: OrderSide
    position_effect: PositionEffect
    quantity: int
    maximum_limit_price: Decimal
    minimum_acceptable_credit: Decimal | None = None
    created_at: datetime
    expires_at: datetime
    model_version_id: UUID
    strategy_id: UUID
    risk_evaluation_id: UUID
    manual_approval_id: UUID | None = None
    # Quote the ticket was bound to, for drift detection at execution time.
    reference_midpoint: Decimal
    nonce: str

    def canonical_bytes(self) -> bytes:
        """Deterministic byte representation used for signing/verification.

        Sorted keys + stable serialisation ensure any field change (tampering)
        produces different bytes and therefore an invalid signature.
        """
        data = self.model_dump(mode="python")
        return json.dumps(
            data, sort_keys=True, separators=(",", ":"), default=_json_default
        ).encode("utf-8")


class SignedTradeTicket(BaseModel):
    """A payload plus its detached Ed25519 signature (hex)."""

    payload: TradeTicketPayload
    signature: str = Field(description="hex-encoded Ed25519 signature of canonical_bytes")


class TicketVerification(BaseModel):
    """Result of verifying a ticket (signature + expiry + single-use + drift)."""

    valid: bool
    signature_valid: bool
    expired: bool
    already_used: bool
    price_drift_ok: bool
    reasons: list[str] = Field(default_factory=list)
