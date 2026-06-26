"""``risk_engine`` — the deterministic, pure risk-decision engine.

The AI/LLM never reaches this code with anything other than a fully validated
:class:`~risk_engine.models.RiskContext`. The engine cannot be overridden by an
AI response: ``evaluate`` is a pure function of its inputs. This is the heart of
safety rule §2.3 ("No direct unrestricted AI execution").
"""

from __future__ import annotations

from .engine import evaluate
from .models import (
    AccountState,
    ProposedTrade,
    RiskContext,
    RiskDecision,
    RiskLimits,
    RuleResult,
    TicketCheck,
)

__all__ = [
    "AccountState",
    "ProposedTrade",
    "RiskContext",
    "RiskDecision",
    "RiskLimits",
    "RuleResult",
    "TicketCheck",
    "evaluate",
]
