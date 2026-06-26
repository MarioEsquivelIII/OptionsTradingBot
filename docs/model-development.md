# Model Development Guide

OptionPilot does **not** rely on an LLM to predict price direction. The LLM is used
only for summarizing verified information, extracting structured events, comparing
evidence, and writing human-readable theses/explanations. Direction, sizing,
probabilities, and risk are **deterministic/statistical**.

## Baseline model (this slice)

[`optionpilot/signal_engine/baseline.py`](../apps/api/optionpilot/signal_engine/baseline.py)
is an explainable linear model over momentum/trend features (5d/20d returns, price
vs. SMA20, RSI, 1d return). It outputs a directional probability, confidence,
expected move (vol × √time), horizon, and **per-feature contributions** so every
prediction is explainable. It is **frozen** during operation (no self-retraining,
spec §11).

Features are computed chronologically from historical bars
([`features.py`](../apps/api/optionpilot/signal_engine/features.py)) — no future
data, no shuffling.

## Champion / challenger

- `model_versions` is the registry (TRAINING/CHALLENGER/CHAMPION/REJECTED/RETIRED).
- A seeded **CHAMPION** drives live recommendations; **every signal records its
  `model_version_id`**.
- `POST /api/v1/models/{id}/promote` demotes the current champion and promotes the
  target (admin only, audited). Challengers may generate shadow recommendations but
  cannot control execution.

## Data-leakage protection (when you train a real model)

- Use **chronological** train/validation/test splits; never shuffle time series.
- Save the exact feature-generation code, the model version, the data range and a
  data hash, and the code commit hash (fields exist on `model_versions`).
- Include transaction costs and spreads; test on unseen periods.
- Do not train on paper results that contain future information.

## Confidence calibration

The dashboard groups predictions into 50–59 / 60–69 / 70–79 / 80–89 / 90–100 and
shows trades, win rate, and P&L per bucket. **Confidence is not used for position
sizing until calibration is demonstrated** (spec §16.4).

## Roadmap (deferred)

scikit-learn/XGBoost challengers, an MLflow-style registry with artifacts,
automated champion/challenger evaluation, and calibration-driven sizing. The
interfaces and registry table are already in place.
