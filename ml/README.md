# ML

This directory mirrors the spec's ML layout. In this vertical slice the working
model code lives under the API package so it ships and is tested with the rest of
the system:

- **features/** → implemented in
  [`apps/api/optionpilot/signal_engine/features.py`](../apps/api/optionpilot/signal_engine/features.py)
  (chronological, no future data).
- **training/** → deferred. The current model is a transparent, hand-set
  explainable baseline ([`signal_engine/baseline.py`](../apps/api/optionpilot/signal_engine/baseline.py));
  a scikit-learn/XGBoost training pipeline with chronological splits is the next
  step.
- **evaluation/** → promotion-time statistics (bootstrap CI, sensitivity, Monte
  Carlo, risk of ruin) live in
  [`optionpilot/promotion/statistics.py`](../apps/api/optionpilot/promotion/statistics.py).
- **registry/** → the `model_versions` table is the registry; a seeded CHAMPION
  drives recommendations and every signal records its `model_version_id`. An
  MLflow-style artifact store is the scale-out target.
- **notebooks/** → exploratory notebooks (none committed yet).

See [docs/model-development.md](../docs/model-development.md) for the full approach,
including data-leakage protection and champion/challenger workflow.
