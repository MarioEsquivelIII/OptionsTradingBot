"""Source verification + event fingerprinting (spec §9).

Verification rule (§9.2): a news-driven trade normally requires either
* one Tier-1 primary source **plus** one independent Tier-2 confirmation, or
* two independent Tier-2 sources.

A direct official filing can be sufficient on its own, but the agent must still
look for contradictory evidence. Tier-4 (social/unverified) can create a lead but
never independently justifies a trade.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from datetime import date

from trading_domain.enums import SourceTier, VerificationStatus

from .catalyst import SourceSignal


@dataclass(frozen=True)
class VerificationResult:
    status: VerificationStatus
    is_tradable: bool
    has_contradictions: bool
    rationale: list[str] = field(default_factory=list)


def verify_sources(sources: list[SourceSignal]) -> VerificationResult:
    """Apply the §9.2 verification rule to a set of sources."""
    rationale: list[str] = []
    supporting = [s for s in sources if not s.contradicts]
    contradicting = [s for s in sources if s.contradicts]
    has_contradictions = len(contradicting) > 0

    tier1_primary = [s for s in supporting if s.is_primary and s.tier == SourceTier.TIER_1]
    independent_tier2 = [s for s in supporting if s.tier == SourceTier.TIER_2 and s.independent]

    tradable = False
    if tier1_primary and independent_tier2:
        tradable = True
        rationale.append("Tier-1 primary + independent Tier-2 confirmation")
    elif len(independent_tier2) >= 2:
        tradable = True
        rationale.append("Two independent Tier-2 sources")
    elif tier1_primary:
        # A direct official filing alone can be sufficient, but flag the lack of
        # independent confirmation for the reviewer.
        tradable = True
        rationale.append("Direct Tier-1 official filing (no independent confirmation yet)")
    else:
        rationale.append("Insufficient corroboration for a news-driven trade")

    if has_contradictions:
        rationale.append(f"{len(contradicting)} contradicting source(s) present")

    if not supporting:
        status = VerificationStatus.UNVERIFIED
    elif has_contradictions and not tradable:
        status = VerificationStatus.CONTRADICTED
    elif tradable:
        status = VerificationStatus.VERIFIED
    else:
        status = VerificationStatus.PENDING

    return VerificationResult(
        status=status,
        is_tradable=tradable,
        has_contradictions=has_contradictions,
        rationale=rationale,
    )


def _normalise(text: str) -> str:
    text = text.lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text)
    return " ".join(text.split())


def event_fingerprint(
    *, tickers: list[str], event_type: str, occurred_on: date, headline: str
) -> str:
    """Stable fingerprint to deduplicate repeated reporting of the same event.

    Built from the sorted tickers, event type, the day it occurred, and the
    significant tokens of the headline (so paraphrased headlines about the same
    event collapse to the same fingerprint).
    """
    tokens = sorted(set(_normalise(headline).split()))
    significant = [t for t in tokens if len(t) > 3][:8]
    basis = "|".join(
        [
            ",".join(sorted(t.upper() for t in tickers)),
            event_type,
            occurred_on.isoformat(),
            " ".join(significant),
        ]
    )
    return hashlib.sha256(basis.encode("utf-8")).hexdigest()[:32]
