"""Ed25519 signing / verification for trade tickets.

The signer owns the private key (loaded from ``TICKET_SIGNING_KEY_PEM`` or, for
dev/paper, generated ephemerally). Verification combines four independent checks:

1. **signature** — detects tampering (any payload change invalidates it),
2. **expiry**    — short TTL, ticket is invalid after ``expires_at``,
3. **single-use**— a nonce store records consumed tickets (replay protection),
4. **price drift** — the live quote must still be within tolerance of the bound
   reference midpoint, else the ticket is stale.

A ticket is only ``valid`` when all applicable checks pass.
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from trading_domain.enums import BrokerName, OrderSide, PositionEffect

from .models import SignedTradeTicket, TicketVerification, TradeTicketPayload


class NonceStore:
    """Protocol-ish base for single-use enforcement. Override for Redis/DB."""

    def is_used(self, nonce: str) -> bool:  # pragma: no cover - interface
        raise NotImplementedError

    def mark_used(self, nonce: str) -> None:  # pragma: no cover - interface
        raise NotImplementedError


class InMemoryNonceStore(NonceStore):
    """In-memory nonce store for tests and single-process dev."""

    def __init__(self) -> None:
        self._used: set[str] = set()

    def is_used(self, nonce: str) -> bool:
        return nonce in self._used

    def mark_used(self, nonce: str) -> None:
        self._used.add(nonce)


class TicketSigner:
    def __init__(self, private_key: Ed25519PrivateKey, default_ttl_seconds: int = 120) -> None:
        self._private_key = private_key
        self._public_key: Ed25519PublicKey = private_key.public_key()
        self.default_ttl_seconds = default_ttl_seconds

    # ----- construction -----
    @classmethod
    def from_pem(cls, pem: str, default_ttl_seconds: int = 120) -> TicketSigner:
        if pem.strip():
            key = serialization.load_pem_private_key(pem.encode("utf-8"), password=None)
            if not isinstance(key, Ed25519PrivateKey):
                raise ValueError("TICKET_SIGNING_KEY_PEM must be an Ed25519 private key")
        else:
            # Ephemeral key: tickets do not survive a restart. Acceptable for
            # dev/paper only; production must supply a persistent PEM.
            key = Ed25519PrivateKey.generate()
        return cls(key, default_ttl_seconds)

    @property
    def public_key_pem(self) -> str:
        return self._public_key.public_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PublicFormat.SubjectPublicKeyInfo,
        ).decode("utf-8")

    # ----- issue -----
    def issue(
        self,
        *,
        user_id: UUID,
        recommendation_id: UUID,
        trade_cycle_id: UUID,
        broker: BrokerName,
        account_reference: str,
        option_symbol: str,
        side: OrderSide,
        position_effect: PositionEffect,
        quantity: int,
        maximum_limit_price: Decimal,
        reference_midpoint: Decimal,
        model_version_id: UUID,
        strategy_id: UUID,
        risk_evaluation_id: UUID,
        manual_approval_id: UUID | None = None,
        minimum_acceptable_credit: Decimal | None = None,
        ttl_seconds: int | None = None,
        now: datetime | None = None,
    ) -> SignedTradeTicket:
        issued_at = now or datetime.now(UTC)
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        from datetime import timedelta

        payload = TradeTicketPayload(
            ticket_id=uuid4(),
            user_id=user_id,
            recommendation_id=recommendation_id,
            trade_cycle_id=trade_cycle_id,
            broker=broker,
            account_reference=account_reference,
            option_symbol=option_symbol,
            side=side,
            position_effect=position_effect,
            quantity=quantity,
            maximum_limit_price=maximum_limit_price,
            minimum_acceptable_credit=minimum_acceptable_credit,
            created_at=issued_at,
            expires_at=issued_at + timedelta(seconds=ttl),
            model_version_id=model_version_id,
            strategy_id=strategy_id,
            risk_evaluation_id=risk_evaluation_id,
            manual_approval_id=manual_approval_id,
            reference_midpoint=reference_midpoint,
            nonce=secrets.token_hex(16),
        )
        signature = self._private_key.sign(payload.canonical_bytes()).hex()
        return SignedTradeTicket(payload=payload, signature=signature)

    # ----- verify -----
    def verify(
        self,
        ticket: SignedTradeTicket,
        *,
        nonce_store: NonceStore | None = None,
        current_midpoint: Decimal | None = None,
        price_drift_pct: Decimal = Decimal("0.02"),
        now: datetime | None = None,
    ) -> TicketVerification:
        now = now or datetime.now(UTC)
        reasons: list[str] = []

        # 1. signature / tamper
        signature_valid = True
        try:
            self._public_key.verify(
                bytes.fromhex(ticket.signature), ticket.payload.canonical_bytes()
            )
        except (InvalidSignature, ValueError):
            signature_valid = False
            reasons.append("signature invalid (tampered or wrong key)")

        # 2. expiry
        expired = now >= ticket.payload.expires_at
        if expired:
            reasons.append("ticket expired")

        # 3. single use
        already_used = bool(nonce_store and nonce_store.is_used(ticket.payload.nonce))
        if already_used:
            reasons.append("ticket already used (replay)")

        # 4. price drift
        price_drift_ok = True
        if current_midpoint is not None:
            ref = ticket.payload.reference_midpoint
            if ref > 0:
                drift = abs(current_midpoint - ref) / ref
                if drift > price_drift_pct:
                    price_drift_ok = False
                    reasons.append(f"price drifted {drift:.4f} beyond {price_drift_pct}")

        valid = signature_valid and not expired and not already_used and price_drift_ok
        return TicketVerification(
            valid=valid,
            signature_valid=signature_valid,
            expired=expired,
            already_used=already_used,
            price_drift_ok=price_drift_ok,
            reasons=reasons,
        )

    def consume(self, ticket: SignedTradeTicket, nonce_store: NonceStore) -> None:
        """Mark a ticket's nonce used. Call exactly once, after a successful submit."""
        nonce_store.mark_used(ticket.payload.nonce)
