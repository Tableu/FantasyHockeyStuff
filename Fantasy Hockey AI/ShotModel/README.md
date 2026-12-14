# ShotModel

Expected goals and the description of a shot, shared by training and the ingestion pipeline
(plan stat-verification, 2026-12-13).

- `shot_features.py` -- pure pandas, no database. `build()` gives the xG model's features per
  unblocked attempt; `chance_events()` + `danger()` give Natural Stat Trick's scoring-chance value
  (offensive-zone location 1/2/3, +1 rebound, +1 rush, -1 blocked; chance >= 2, high danger >= 3).
  The pipeline (`calc/xg_model.py`, `calc/chances.py`) loads this file by path.
- `train_xg.py` -- fits xG version `fit_v2` (LightGBM) through the read-only login
  (`nhlstats_db.py`, credentials in the gitignored `databaseCredentials.txt`):
  `extract`, `evaluate --fit 2023-24 --test 2024-25` (decide), `--fit 2023-24,2024-25 --test
  2025-26` (confirm), `final --fit 2023-24,2024-25,2025-26` -> `models/xg_v2.txt` + `.json`.

fit_v2 against the naive_v1 lookup it replaced: AUC .789 vs .660, log loss .218 vs .253 on 2025-26
held out; 2026-27 5v5 xG 2,184 against 2,163 goals (naive_v1: about 20% high). Which version the
pipeline runs is the database's choice (Analytics.CalculationVersions, one active per metric).
