# Data directory

- `data/raw/`: public downloads (gitignored). Fetch with `python scripts/download_datasets.py`;
  every attempt, including failed ones, is logged in
  `reports/dataset_download_log.json`.
- `data/processed/`: adapter outputs such as `hillstrom_womens_vs_none.csv`
  or `online_retail_split.csv` (gitignored).
- `data/synthetic/demo_experiment.csv`: a small synthetic sample produced by
  `make demo`. The API's demo endpoint writes its own copy to the upload directory
  and never modifies this file.
- `data/uploads/` and `data/experimentiq.db`: local runtime state (gitignored).

See `docs/DATASETS.md` for sources, licenses, and support status.
