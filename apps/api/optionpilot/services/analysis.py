"""Analysis pipeline (spec §11, §12, §16.5).

Turns a user idea (or a scanned ticker) into a persisted signal + recommendation:

  recent news → catalyst classification + verification → market data → features →
  baseline momentum signal → news-centered direction blend → option selection
  (expiration aligned to the catalyst when known) → catalyst score from REAL
  sources → recommendation (BUY_CALL / BUY_PUT / WATCH / NO_TRADE) with supporting
  AND contradictory evidence.

Direction is decided by verified news + the deterministic model, never by the LLM
alone. The LLM classifies news and writes the human-readable thesis; it never
controls execution (§2.3).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from trading_domain.enums import (
    AnalysisStatus,
    ModelStatus,
    RecommendationStatus,
    RecommendedAction,
    SignalDirection,
    SourceTier,
)

from ..ai import ThesisInput
from ..core.providers import Providers
from ..db.models import (
    EventCompanyImpact,
    ModelVersion,
    NewsEvent,
    NewsSource,
    TradeRecommendation,
    TradeSignal,
    User,
    UserIdea,
)
from ..news_intelligence import (
    DirectionalClarity,
    MaterialityLevel,
    ModelAgreement,
    NewsContext,
    OptionsLiquiditySignal,
    SourceSignal,
    analyze_news,
    blend_direction,
    classify_source_tier,
    compute_catalyst_score,
    event_fingerprint,
)
from ..option_selection import SelectionConfig, select_contract
from ..signal_engine import SignalPrediction, build_features, predict

_CLARITY_BY_MATERIALITY = {
    MaterialityLevel.TRANSFORMATIVE: DirectionalClarity.CLEAR,
    MaterialityLevel.MEANINGFUL: DirectionalClarity.CLEAR,
    MaterialityLevel.MODERATE: DirectionalClarity.LIKELY,
    MaterialityLevel.SMALL: DirectionalClarity.MIXED,
    MaterialityLevel.NONE: DirectionalClarity.NONE,
}


@dataclass
class AnalysisOutput:
    signal: TradeSignal
    recommendation: TradeRecommendation
    action: RecommendedAction
    rejected_contracts: list[dict]


@dataclass
class AutoTradeDecision:
    """Result of the autonomous-trade conviction gate."""

    trade: bool
    reason: str


def should_auto_trade(
    output: AnalysisOutput,
    *,
    min_catalyst: int,
    min_confidence: Decimal,
    require_news_led: bool = True,
    require_agreement: bool = True,
) -> AutoTradeDecision:
    """Decide whether a scanned recommendation is strong enough to auto paper-trade.

    This is the *first* gate (conviction): a directional, news-led recommendation
    with a concrete contract that clears a HIGH catalyst + confidence bar and on
    which the verified news and the deterministic price model fully agree. It is
    intentionally selective — "only when very confident". The deterministic risk
    engine inside :class:`ExecutionService` is the *final*, unbypassable gate
    (spread / liquidity / position size / loss limits / kill switch). Both must
    pass before any paper order is placed; neither alone trades.

    Note: ``catalyst_score`` (0-100) is the bot's conviction measure, not a
    calibrated probability of profit — a true win-rate needs a real track record.
    """
    rec = output.recommendation
    if output.action not in (RecommendedAction.BUY_CALL, RecommendedAction.BUY_PUT):
        return AutoTradeDecision(False, f"action is {output.action.value}")
    if not rec.contract_symbol:
        return AutoTradeDecision(False, "no tradable contract selected")
    if require_news_led and output.signal.source_type != "AI_DISCOVERED":
        return AutoTradeDecision(False, "direction not led by verified news")
    catalyst = rec.catalyst_score or 0
    if catalyst < min_catalyst:
        return AutoTradeDecision(False, f"catalyst {catalyst} < {min_catalyst}")
    confidence = rec.confidence or Decimal("0")
    if confidence < min_confidence:
        return AutoTradeDecision(False, f"confidence {confidence:.2f} < {min_confidence:.2f}")
    if require_agreement and (rec.model_agreement_score or 0) < 10:
        return AutoTradeDecision(False, "news and price model do not fully agree")
    return AutoTradeDecision(
        True, f"news-led, catalyst {catalyst}, confidence {confidence:.2f}, models agree"
    )


async def _champion_model(session: AsyncSession) -> ModelVersion:
    model = (
        await session.execute(
            select(ModelVersion).where(ModelVersion.status == ModelStatus.CHAMPION.value).limit(1)
        )
    ).scalar_one_or_none()
    if model is None:
        from ..signal_engine import BASELINE_MODEL_NAME, BASELINE_MODEL_VERSION

        model = ModelVersion(
            model_name=BASELINE_MODEL_NAME,
            semantic_version=BASELINE_MODEL_VERSION,
            status=ModelStatus.CHAMPION.value,
            features_json={"features": ["return_5d", "return_20d", "price_vs_sma20", "rsi_14"]},
            metrics_json={},
            promoted_at=datetime.now(UTC),
        )
        session.add(model)
        await session.flush()
    return model


class AnalysisService:
    def __init__(self, session: AsyncSession, providers: Providers) -> None:
        self.session = session
        self.providers = providers

    async def analyze_ticker(
        self,
        user: User,
        ticker: str,
        *,
        requested_direction: str = "AI_DECIDES",
        user_thesis: str | None = None,
        user_idea_id=None,
        now: datetime | None = None,
    ) -> AnalysisOutput:
        now = now or datetime.now(UTC)
        ticker = ticker.upper()
        md = self.providers.market_data
        model = await _champion_model(self.session)

        # --- market data ---
        underlying = await md.get_underlying_quote(ticker)
        bars = await md.get_historical_bars(ticker, now - timedelta(days=120), now, "1Day")
        chain = await md.get_option_chain(
            ticker,
            now.date() + timedelta(days=1),
            now.date() + timedelta(days=self.providers.settings.option_max_dte),
        )
        features = build_features(bars)

        # --- recent news -> catalyst (news-centered) ---
        news = await analyze_news(
            self.providers.llm,
            self.providers.news_provider,
            ticker,
            lookback_days=self.providers.settings.news_lookback_days,
            max_articles=self.providers.settings.news_max_articles,
            now=now,
        )

        # --- traded direction: explicit user request > material news > momentum ---
        momentum = predict(features)
        final_dir, final_conf, direction_source = blend_direction(
            momentum.direction, momentum.confidence, news, requested_direction
        )
        prediction = SignalPrediction(
            direction=final_dir,
            probability_up=momentum.probability_up,
            confidence=final_conf,
            expected_move_pct=momentum.expected_move_pct,
            horizon_days=momentum.horizon_days,
            contributions=momentum.contributions,
        )

        # --- option selection (expiration aligned to the catalyst when known) ---
        settings = self.providers.settings
        selection = select_contract(
            direction=prediction.direction,
            chain=chain,
            as_of=now.date(),
            expected_move_pct=prediction.expected_move_pct,
            underlying_price=underlying.price,
            catalyst_date=news.event_date,
            horizon_days=prediction.horizon_days,
            config=SelectionConfig(
                min_dte=settings.option_min_dte, max_dte=settings.option_max_dte
            ),
        )
        selected = selection.selected

        # --- catalyst score from REAL news sources (§10) ---
        exp_ok = True
        if selected is not None and news.event_date is not None:
            exp_ok = selected.contract.expiration >= news.event_date
        liquidity = OptionsLiquiditySignal(
            relative_spread=selected.contract.relative_spread if selected else None,
            volume=selected.contract.volume if selected else None,
            open_interest=selected.contract.open_interest if selected else None,
            expiration_after_catalyst=exp_ok,
            has_tradable_contract=selected is not None,
        )
        if news.article_count == 0 or news.direction == SignalDirection.NEUTRAL:
            agreement = (
                ModelAgreement.PARTIAL if momentum.confidence >= 0.4 else ModelAgreement.CONFLICT
            )
            clarity = DirectionalClarity.MIXED
        else:
            agreement = (
                ModelAgreement.FULL
                if news.direction == momentum.direction
                else ModelAgreement.CONFLICT
            )
            clarity = _CLARITY_BY_MATERIALITY[news.materiality]
        sources = news.source_signals or [
            SourceSignal(SourceTier.TIER_4, is_primary=False, independent=False)
        ]
        score = compute_catalyst_score(
            sources=sources,
            materiality=news.materiality,
            directional=clarity,
            hours_since_public=news.hours_since_public,
            price_reaction_pct=Decimal(str(features.return_1d)),
            options=liquidity,
            model_agreement=agreement,
        )

        # --- thesis (LLM writes prose from verified inputs; never decides) ---
        contributions = prediction.contributions
        news_points = [f"[{a.source}] {a.headline}" for a in news.articles[:3]]
        supporting = news_points + [f"{k}: {v:+.3f}" for k, v in contributions.items() if v != 0]
        contradictory = (["Contradicting coverage present"] if news.has_contradictions else []) + [
            f"{k}: {v:+.3f}"
            for k, v in contributions.items()
            if (v < 0) == (prediction.direction == SignalDirection.BULLISH) and v != 0
        ]
        thesis = await self.providers.llm.build_thesis(
            ThesisInput(
                ticker=ticker,
                direction=prediction.direction.value,
                confidence=prediction.confidence,
                expected_move_pct=float(prediction.expected_move_pct),
                catalyst_headline=news.primary_headline or user_thesis,
                catalyst_score=score.total,
                supporting_points=supporting,
                contradictory_points=contradictory,
                model_contributions=contributions,
            )
        )

        # --- persist the news event for transparency (best-effort) ---
        news_event_id = await self._persist_news(ticker, news, now)

        # --- persist signal ---
        source_type = (
            "AI_DISCOVERED"
            if direction_source == "news"
            else ("USER_IDEA" if user_idea_id else "MANUAL_TEST")
        )
        signal = TradeSignal(
            user_id=user.id,
            model_version_id=model.id,
            source_type=source_type,
            user_idea_id=user_idea_id,
            news_event_id=news_event_id,
            ticker=ticker,
            direction=prediction.direction.value,
            confidence=Decimal(str(prediction.confidence)),
            expected_move_percentage=prediction.expected_move_pct,
            expected_time_horizon_days=prediction.horizon_days,
            market_regime="trend" if abs(features.price_vs_sma20) > 0.02 else "range",
            thesis_json={
                "summary": thesis.summary,
                "supporting": thesis.supporting,
                "contradictory": thesis.contradictory,
                "contributions": contributions,
                "news": {
                    "direction_source": direction_source,
                    "primary_headline": news.primary_headline,
                    "event_type": news.event_type.value,
                    "article_count": news.article_count,
                    "verification": news.verification_status.value,
                    "rationale": news.rationale,
                    "headlines": [f"[{a.source}] {a.headline}" for a in news.articles[:5]],
                },
            },
            contradictory_evidence_json={"points": thesis.contradictory},
            underlying_price=underlying.price,
            implied_volatility=Decimal(str(features.implied_volatility))
            if features.implied_volatility
            else None,
            generated_at=now,
            expires_at=now + timedelta(days=2),
        )
        self.session.add(signal)
        await self.session.flush()

        # --- persist recommendation ---
        rec = TradeRecommendation(
            signal_id=signal.id,
            recommended_action=selection.action.value,
            confidence=Decimal(str(prediction.confidence)),
            catalyst_score=score.total,
            evidence_score=score.evidence,
            materiality_score=score.materiality,
            directional_clarity_score=score.directional,
            freshness_score=score.freshness,
            options_quality_score=score.options_quality,
            model_agreement_score=score.model_agreement,
            status=RecommendationStatus.PROPOSED.value,
            rejection_reasons_json={
                "rejected_contracts": [r.__dict__ for r in selection.rejected[:10]]
            },
            expires_at=now + timedelta(days=2),
        )
        if selected is not None:
            rec.option_type = selected.contract.option_type.value
            rec.suggested_expiration = selected.contract.expiration
            rec.suggested_strike = selected.contract.strike
            rec.contract_symbol = selected.contract.option_symbol
            rec.suggested_quantity = 1
            rec.maximum_entry_price = selected.contract.ask
            rec.estimated_maximum_loss = selected.max_loss_per_contract
        self.session.add(rec)
        await self.session.flush()

        if user_idea_id is not None:
            idea = await self.session.get(UserIdea, user_idea_id)
            if idea is not None:
                idea.analysis_status = AnalysisStatus.COMPLETED.value
                idea.linked_recommendation_id = rec.id

        return AnalysisOutput(
            signal=signal,
            recommendation=rec,
            action=selection.action,
            rejected_contracts=[r.__dict__ for r in selection.rejected],
        )

    async def _persist_news(self, ticker: str, news: NewsContext, now: datetime):
        """Persist the catalyst as a NewsEvent + sources + company impact (deduped)."""
        if news.article_count == 0 or not news.articles:
            return None
        occurred = max(news.articles, key=lambda a: a.published_at).published_at
        headline = news.primary_headline or news.articles[0].headline
        fp = event_fingerprint(
            tickers=[ticker],
            event_type=news.event_type.value,
            occurred_on=occurred.date(),
            headline=headline,
        )
        existing = (
            await self.session.execute(select(NewsEvent).where(NewsEvent.event_fingerprint == fp))
        ).scalar_one_or_none()
        if existing is not None:
            return existing.id

        event = NewsEvent(
            canonical_headline=headline[:1000],
            summary=(news.rationale or "")[:1000],
            event_type=news.event_type.value,
            event_occurred_at=occurred,
            first_published_at=occurred,
            first_detected_at=now,
            source_status=news.verification_status.value,
            verification_status=news.verification_status.value,
            event_fingerprint=fp,
        )
        self.session.add(event)
        await self.session.flush()
        for a in news.articles[:8]:
            tier = classify_source_tier(a.source)
            self.session.add(
                NewsSource(
                    news_event_id=event.id,
                    publisher=(a.source or "unknown")[:255],
                    source_url=(a.url or None),
                    source_type="FINANCIAL_NEWS",
                    source_tier=tier.value,
                    is_primary_source=(tier == SourceTier.TIER_1),
                    supports_thesis=True,
                    published_at=a.published_at,
                    retrieved_at=now,
                )
            )
        self.session.add(
            EventCompanyImpact(
                news_event_id=event.id,
                ticker=ticker,
                company_name=ticker,
                relationship_type="OTHER",
                direct_beneficiary=(news.direction == SignalDirection.BULLISH),
                estimated_financial_materiality=news.materiality.value,
                reasoning_json={"rationale": news.rationale, "direction": news.direction.value},
            )
        )
        await self.session.flush()
        return event.id
