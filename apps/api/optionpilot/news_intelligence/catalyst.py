"""Catalyst scoring (spec §10).

A 0–100 score across six components. The component point ceilings and the
pass thresholds are exactly as specified and are configurable. The scorer is
pure and deterministic; the inputs are produced by source verification and
option-liquidity analysis (never free-form AI text).

Components (max):
* evidence quality        25
* financial materiality   20
* directional clarity     15
* freshness / reaction    15
* options quality         15
* model agreement         10
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from trading_domain.enums import SourceTier


class MaterialityLevel(str, Enum):
    TRANSFORMATIVE = "TRANSFORMATIVE"
    MEANINGFUL = "MEANINGFUL"
    MODERATE = "MODERATE"
    SMALL = "SMALL"
    NONE = "NONE"


class DirectionalClarity(str, Enum):
    CLEAR = "CLEAR"
    LIKELY = "LIKELY"
    MIXED = "MIXED"
    NONE = "NONE"


class ModelAgreement(str, Enum):
    FULL = "FULL"
    PARTIAL = "PARTIAL"
    CONFLICT = "CONFLICT"


@dataclass(frozen=True)
class SourceSignal:
    tier: SourceTier
    is_primary: bool
    independent: bool
    contradicts: bool = False


@dataclass(frozen=True)
class OptionsLiquiditySignal:
    relative_spread: Decimal | None
    volume: int | None
    open_interest: int | None
    expiration_after_catalyst: bool
    has_tradable_contract: bool


@dataclass(frozen=True)
class CatalystThresholds:
    min_total: int
    min_evidence: int
    min_options_quality: int

    @staticmethod
    def paper() -> CatalystThresholds:
        return CatalystThresholds(min_total=75, min_evidence=20, min_options_quality=10)

    @staticmethod
    def live() -> CatalystThresholds:
        return CatalystThresholds(min_total=85, min_evidence=20, min_options_quality=12)


@dataclass(frozen=True)
class CatalystScore:
    evidence: int
    materiality: int
    directional: int
    freshness: int
    options_quality: int
    model_agreement: int

    @property
    def total(self) -> int:
        return (
            self.evidence
            + self.materiality
            + self.directional
            + self.freshness
            + self.options_quality
            + self.model_agreement
        )

    def passes(self, thresholds: CatalystThresholds) -> bool:
        return (
            self.total >= thresholds.min_total
            and self.evidence >= thresholds.min_evidence
            and self.options_quality >= thresholds.min_options_quality
        )

    def failed_requirements(self, thresholds: CatalystThresholds) -> list[str]:
        reasons: list[str] = []
        if self.total < thresholds.min_total:
            reasons.append(f"total {self.total} < {thresholds.min_total}")
        if self.evidence < thresholds.min_evidence:
            reasons.append(f"evidence {self.evidence} < {thresholds.min_evidence}")
        if self.options_quality < thresholds.min_options_quality:
            reasons.append(
                f"options_quality {self.options_quality} < {thresholds.min_options_quality}"
            )
        return reasons


# --------------------------------------------------------------------------- #
# Component scorers
# --------------------------------------------------------------------------- #
def score_evidence(sources: list[SourceSignal]) -> int:
    """Evidence quality (max 25). Tier-4-only can never exceed a research lead."""
    supporting = [s for s in sources if not s.contradicts]
    has_primary = any(s.is_primary and s.tier == SourceTier.TIER_1 for s in supporting)
    independent_tier2 = [s for s in supporting if s.tier == SourceTier.TIER_2 and s.independent]
    reputable = [s for s in supporting if s.tier in (SourceTier.TIER_2, SourceTier.TIER_3)]

    if has_primary and (independent_tier2 or len(independent_tier2) >= 1):
        return 25
    if has_primary:
        return 20
    if len(independent_tier2) >= 2:
        return 20
    if len(reputable) >= 2:
        return 15
    if len(reputable) == 1:
        return 5
    return 0  # rumor / Tier-4 only


def score_materiality(level: MaterialityLevel) -> int:
    return {
        MaterialityLevel.TRANSFORMATIVE: 20,
        MaterialityLevel.MEANINGFUL: 15,
        MaterialityLevel.MODERATE: 10,
        MaterialityLevel.SMALL: 5,
        MaterialityLevel.NONE: 0,
    }[level]


def score_directional(clarity: DirectionalClarity) -> int:
    return {
        DirectionalClarity.CLEAR: 15,
        DirectionalClarity.LIKELY: 10,
        DirectionalClarity.MIXED: 5,
        DirectionalClarity.NONE: 0,
    }[clarity]


def score_freshness(hours_since_public: float, price_reaction_pct: Decimal) -> int:
    """Freshness & market reaction (max 15). Newer + smaller move scores higher."""
    reaction = abs(float(price_reaction_pct))
    if hours_since_public <= 24 and reaction < 0.02:
        return 15
    if hours_since_public <= 72 and reaction < 0.05:
        return 10
    if hours_since_public <= 168 and reaction < 0.10:
        return 5
    return 0


def score_options_quality(sig: OptionsLiquiditySignal) -> int:
    """Options quality (max 15)."""
    if not sig.has_tradable_contract or not sig.expiration_after_catalyst:
        return 0
    spread = sig.relative_spread
    vol = sig.volume or 0
    oi = sig.open_interest or 0
    if spread is not None and spread <= Decimal("0.05") and vol >= 100 and oi >= 500:
        return 15
    if spread is not None and spread <= Decimal("0.15") and vol >= 10 and oi >= 100:
        return 10
    if oi >= 25:
        return 5
    return 0


def score_model_agreement(agreement: ModelAgreement) -> int:
    return {
        ModelAgreement.FULL: 10,
        ModelAgreement.PARTIAL: 5,
        ModelAgreement.CONFLICT: 0,
    }[agreement]


def compute_catalyst_score(
    *,
    sources: list[SourceSignal],
    materiality: MaterialityLevel,
    directional: DirectionalClarity,
    hours_since_public: float,
    price_reaction_pct: Decimal,
    options: OptionsLiquiditySignal,
    model_agreement: ModelAgreement,
) -> CatalystScore:
    return CatalystScore(
        evidence=score_evidence(sources),
        materiality=score_materiality(materiality),
        directional=score_directional(directional),
        freshness=score_freshness(hours_since_public, price_reaction_pct),
        options_quality=score_options_quality(options),
        model_agreement=score_model_agreement(model_agreement),
    )
