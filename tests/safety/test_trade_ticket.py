"""Safety tests for the signed trade-ticket system (spec §14, §23).

Verifies the five guarantees: a freshly issued ticket is valid; an unsigned /
tampered ticket is rejected; an expired ticket is rejected; a reused ticket is
rejected; and a ticket whose quote drifted beyond tolerance is rejected.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from optionpilot.ticket import InMemoryNonceStore, SignedTradeTicket, TicketSigner
from trading_domain.enums import BrokerName, OrderSide, PositionEffect

NOW = datetime(2026, 6, 22, 15, 0, 0, tzinfo=UTC)


@pytest.fixture
def signer() -> TicketSigner:
    return TicketSigner.from_pem("", default_ttl_seconds=120)


def _issue(signer: TicketSigner) -> SignedTradeTicket:
    return signer.issue(
        user_id=uuid4(),
        recommendation_id=uuid4(),
        trade_cycle_id=uuid4(),
        broker=BrokerName.ROBINHOOD_AGENTIC,
        account_reference="agentic-acct-ref-001",
        option_symbol="AAA260717C00100000",
        side=OrderSide.BUY,
        position_effect=PositionEffect.TO_OPEN,
        quantity=1,
        maximum_limit_price=Decimal("2.40"),
        reference_midpoint=Decimal("2.35"),
        model_version_id=uuid4(),
        strategy_id=uuid4(),
        risk_evaluation_id=uuid4(),
        now=NOW,
    )


def test_fresh_ticket_is_valid(signer: TicketSigner) -> None:
    ticket = _issue(signer)
    v = signer.verify(ticket, current_midpoint=Decimal("2.35"), now=NOW + timedelta(seconds=5))
    assert v.valid is True
    assert v.signature_valid and not v.expired and not v.already_used and v.price_drift_ok


def test_tampered_ticket_rejected(signer: TicketSigner) -> None:
    ticket = _issue(signer)
    # Mutate the quantity after signing -> signature must fail.
    tampered_payload = ticket.payload.model_copy(update={"quantity": 100})
    tampered = SignedTradeTicket(payload=tampered_payload, signature=ticket.signature)
    v = signer.verify(tampered, now=NOW + timedelta(seconds=5))
    assert v.valid is False
    assert v.signature_valid is False


def test_unsigned_ticket_rejected(signer: TicketSigner) -> None:
    ticket = _issue(signer)
    forged = SignedTradeTicket(payload=ticket.payload, signature="00" * 64)
    v = signer.verify(forged, now=NOW + timedelta(seconds=5))
    assert v.valid is False
    assert v.signature_valid is False


def test_wrong_key_rejected(signer: TicketSigner) -> None:
    ticket = _issue(signer)
    other = TicketSigner.from_pem("")  # different ephemeral key
    v = other.verify(ticket, now=NOW + timedelta(seconds=5))
    assert v.valid is False
    assert v.signature_valid is False


def test_expired_ticket_rejected(signer: TicketSigner) -> None:
    ticket = _issue(signer)
    v = signer.verify(ticket, now=NOW + timedelta(seconds=121))
    assert v.valid is False
    assert v.expired is True


def test_reused_ticket_rejected(signer: TicketSigner) -> None:
    store = InMemoryNonceStore()
    ticket = _issue(signer)
    first = signer.verify(ticket, nonce_store=store, now=NOW + timedelta(seconds=5))
    assert first.valid is True
    signer.consume(ticket, store)
    second = signer.verify(ticket, nonce_store=store, now=NOW + timedelta(seconds=6))
    assert second.valid is False
    assert second.already_used is True


def test_price_drift_rejected(signer: TicketSigner) -> None:
    ticket = _issue(signer)  # reference midpoint 2.35
    # 2.35 -> 2.50 is ~6.4% drift, beyond the 2% default tolerance.
    v = signer.verify(ticket, current_midpoint=Decimal("2.50"), now=NOW + timedelta(seconds=5))
    assert v.valid is False
    assert v.price_drift_ok is False


def test_public_key_pem_exported(signer: TicketSigner) -> None:
    assert "BEGIN PUBLIC KEY" in signer.public_key_pem
