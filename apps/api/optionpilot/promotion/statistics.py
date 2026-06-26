"""Statistical reliability tooling for promotion (spec §15.2).

Bootstrap confidence intervals, sensitivity analyses, Monte-Carlo trade-order
simulation and a risk-of-ruin estimate. Everything is seeded for reproducibility
(a fixed RNG seed) so the same trade history always yields the same verdict.

We never claim statistical certainty — these are decision aids, not guarantees.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class ConfidenceInterval:
    low: float
    point: float
    high: float
    confidence: float


def bootstrap_mean_ci(
    samples: list[float],
    *,
    confidence: float = 0.95,
    n_resamples: int = 10_000,
    seed: int = 12345,
) -> ConfidenceInterval:
    """Percentile bootstrap CI for the mean of ``samples``."""
    if len(samples) < 2:
        point = float(samples[0]) if samples else 0.0
        return ConfidenceInterval(point, point, point, confidence)
    rng = np.random.default_rng(seed)
    arr = np.asarray(samples, dtype=float)
    idx = rng.integers(0, len(arr), size=(n_resamples, len(arr)))
    means = arr[idx].mean(axis=1)
    alpha = (1.0 - confidence) / 2.0
    low, high = np.quantile(means, [alpha, 1.0 - alpha])
    return ConfidenceInterval(float(low), float(arr.mean()), float(high), confidence)


def win_rate_ci(
    wins: int,
    losses: int,
    *,
    confidence: float = 0.95,
    n_resamples: int = 10_000,
    seed: int = 23456,
) -> ConfidenceInterval:
    """Bootstrap CI for the win rate over decisive (win/loss) trades."""
    n = wins + losses
    if n == 0:
        return ConfidenceInterval(0.0, 0.0, 0.0, confidence)
    outcomes = np.array([1.0] * wins + [0.0] * losses)
    return bootstrap_mean_ci(
        outcomes.tolist(), confidence=confidence, n_resamples=n_resamples, seed=seed
    )


def expectancy_without_best(r_multiples: list[float]) -> float:
    """Mean R after removing the single best trade (concentration sensitivity)."""
    if len(r_multiples) <= 1:
        return 0.0
    arr = np.asarray(r_multiples, dtype=float)
    without = np.delete(arr, int(arr.argmax()))
    return float(without.mean())


def expectancy_with_worse_slippage(
    r_multiples: list[float], initial_risks: list[float], extra_cost_per_trade: float
) -> float:
    """Recompute mean R assuming ``extra_cost_per_trade`` dollars of extra slippage.

    Each trade's R is reduced by ``extra_cost / initial_risk``.
    """
    if not r_multiples:
        return 0.0
    r = np.asarray(r_multiples, dtype=float)
    risk = np.asarray(initial_risks, dtype=float)
    risk = np.where(risk <= 0, np.nan, risk)
    adjusted = r - (extra_cost_per_trade / risk)
    return float(np.nanmean(adjusted))


@dataclass(frozen=True)
class MonteCarloResult:
    median_max_drawdown: float
    p95_max_drawdown: float
    risk_of_ruin: float
    n_sims: int


def monte_carlo(
    r_multiples: list[float],
    *,
    risk_fraction: float = 0.02,
    ruin_drawdown: float = 0.5,
    n_sims: int = 5_000,
    seed: int = 34567,
) -> MonteCarloResult:
    """Shuffle trade order many times to estimate drawdown distribution + ruin.

    Each trade changes equity by ``risk_fraction × R``. "Ruin" is reaching a
    peak-to-trough drawdown of ``ruin_drawdown`` (default 50%).
    """
    if len(r_multiples) < 2:
        return MonteCarloResult(0.0, 0.0, 0.0, n_sims)
    rng = np.random.default_rng(seed)
    arr = np.asarray(r_multiples, dtype=float)
    max_dds = np.empty(n_sims)
    ruined = 0
    for i in range(n_sims):
        order = rng.permutation(arr)
        equity = np.cumprod(1.0 + risk_fraction * order)
        running_peak = np.maximum.accumulate(equity)
        dd = (equity - running_peak) / running_peak
        worst = float(dd.min())
        max_dds[i] = worst
        if worst <= -ruin_drawdown:
            ruined += 1
    return MonteCarloResult(
        median_max_drawdown=float(np.median(max_dds)),
        p95_max_drawdown=float(np.quantile(max_dds, 0.05)),  # 5th pct = worst 95% bound
        risk_of_ruin=ruined / n_sims,
        n_sims=n_sims,
    )
