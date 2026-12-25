# Roadmap

- Pillow 13.1.0 and a fixed LightGBM as soon as they are released (see `docs/SECURITY.md`)
- Bias-corrected estimates after an early stop
- Better intervals for skewed metrics with very unequal arms: coverage under a real lift is
  93.4%, and ratio metrics have no valid interval there
- Authentication and per-user experiments
- A persistent job queue in place of in-process background tasks
- CUPED as a pre-registered primary analysis (see `reports/ONLINE_RETAIL_REPORT.md`)
- Ingestion adapters for ASOS (sequential) and Criteo (uplift)
- Always-valid inference (mSPRT or confidence sequences) after validation
- Interim looks for continuous and one-sided primary metrics
- Group-sequential monitoring for A/B/n tests (dropping arms at interim looks)
- EconML causal forests with published diagnostics
- Zero-inflated revenue models with posterior predictive checks
