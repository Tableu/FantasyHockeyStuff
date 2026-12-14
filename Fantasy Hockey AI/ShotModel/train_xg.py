#!/usr/bin/env python
"""Fits the expected-goals model (xG version 2) on unblocked shot attempts.

Replaces pipeline calc/xg_model.py's naive_v1, a hand-set lookup by distance bucket and shot
type that was never fit: against Natural Stat Trick (2026-27 to Dec 12) its 5v5 xG ran 18%
above actual goals and its other-strength xG 27% below (plan stat-verification).

Reads NHLStats through the read-only login (nhlstats_db.py), caches the shots and plays it pulls
under data/, builds features with shot_features.build, and fits LightGBM.

    python train_xg.py extract                               # pull every season to data/
    python train_xg.py evaluate --fit 2023-24 --test 2024-25   # decide (tune here)
    python train_xg.py evaluate --fit 2023-24,2024-25 --test 2025-26   # confirm once
    python train_xg.py final --fit 2023-24,2024-25,2025-26     # writes models/xg_v2.txt + .json

Two-season rule: choices are made on 2024-25 and confirmed once on 2025-26.
"""

import argparse
import json
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import log_loss, roc_auc_score

import shot_features

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
MODELS = HERE / "models"
PARAMS = {
    "objective": "binary", "learning_rate": 0.05, "num_leaves": 31, "min_data_in_leaf": 200,
    "feature_fraction": 0.9, "bagging_fraction": 0.9, "bagging_freq": 1, "lambda_l2": 1.0,
    "verbose": -1, "seed": 7,
}
ROUNDS = 2000


def extract():
    import nhlstats_db
    DATA.mkdir(exist_ok=True)
    cn = nhlstats_db.connect()
    seasons = pd.read_sql("SELECT SeasonID, DisplayName FROM Reference.Seasons", cn)
    for sid, name in zip(seasons.SeasonID, seasons.DisplayName):
        games = f"SELECT GameID FROM Game.Games WHERE SeasonID = {sid} AND GameType IN ('2', '3')"
        shots = pd.read_sql(f"""
            SELECT s.ShotID, s.PlayID, s.GameID, s.TeamID, g.HomeTeamID, s.PeriodNumber, s.PeriodTimeSeconds,
                   s.ShotType, s.XCoordinate, s.YCoordinate, s.DistanceFeet, s.AngleDegrees, s.StrengthCode,
                   CAST(s.IsBlocked AS INT) IsBlocked, CAST(s.IsMissed AS INT) IsMissed, CAST(s.IsGoal AS INT) IsGoal,
                   CAST(ISNULL(gl.IsEmptyNet, 0) AS INT) IsEmptyNetGoal
            FROM Game.Shots s JOIN Game.Games g ON g.GameID = s.GameID
            LEFT JOIN Game.Goals gl ON gl.ShotID = s.ShotID
            WHERE s.GameID IN ({games})""", cn)
        if shots.empty:
            continue
        plays = pd.read_sql(f"""
            SELECT PlayID, GameID, PeriodNumber, PeriodTimeSeconds, EventType, TeamID, XCoordinate, YCoordinate
            FROM Game.Plays WHERE GameID IN ({games})""", cn)
        shots.to_parquet(DATA / f"shots_{name}.parquet", index=False)
        plays.to_parquet(DATA / f"plays_{name}.parquet", index=False)
        print(f"{name}: {len(shots)} shots, {len(plays)} plays")


def load(seasons):
    frames = []
    for name in seasons:
        shots = pd.read_parquet(DATA / f"shots_{name}.parquet")
        plays = pd.read_parquet(DATA / f"plays_{name}.parquet")
        f = shot_features.build(shots, plays)
        unblocked = shots[shots.IsBlocked == 0].set_index("ShotID")
        f["IsGoal"] = f.ShotID.map(unblocked.IsGoal).values
        f["GameID"] = f.ShotID.map(unblocked.GameID).values
        f["StrengthCode"] = f.ShotID.map(unblocked.StrengthCode).values
        f["ShotTypeRaw"] = f.ShotID.map(unblocked.ShotType).values
        f["season"] = name
        frames.append(f)
    return pd.concat(frames, ignore_index=True)


def naive(df):
    """naive_v1, as pipeline calc/xg_model.py computes it (copied: no nhl_pipeline import here)."""
    buckets = ((10, 0.18), (20, 0.12), (30, 0.07), (45, 0.04), (float("inf"), 0.02))
    mult = {"tip-in": 1.4, "deflected": 1.4, "wrist": 1.0, "snap": 1.0, "slap": 0.85, "backhand": 0.9, "wrap-around": 0.8}
    d = df.distance.fillna(30.0)
    base = np.select([d < t for t, _ in buckets], [p for _, p in buckets])
    return np.minimum(base * df.ShotTypeRaw.map(mult).fillna(1.0).values, 0.95)


def strength_label(df):
    sk = df.shooter_skaters.astype("Int64").astype(str) + "v" + df.defender_skaters.astype("Int64").astype(str)
    lab = np.where(df.empty_net_against == 1, "EN against", np.where(df.own_net_empty == 1, "own net empty",
                   np.where(sk == "5v5", "5v5", np.where(df.shooter_skaters > df.defender_skaters, "PP",
                   np.where(df.shooter_skaters < df.defender_skaters, "PK", "even other")))))
    return pd.Series(lab, index=df.index)


def fit(train, rounds=None):
    X, y = shot_features.matrix(train), train.IsGoal
    if rounds is None:
        games = np.sort(train.GameID.unique())
        cut = games[int(len(games) * 0.85)]
        tr, va = train.GameID < cut, train.GameID >= cut
        dtr = lgb.Dataset(X[tr], y[tr], categorical_feature=shot_features.CATEGORICAL)
        dva = lgb.Dataset(X[va], y[va], reference=dtr)
        m = lgb.train(PARAMS, dtr, ROUNDS, valid_sets=[dva], callbacks=[lgb.early_stopping(100, verbose=False)])
        rounds = m.best_iteration
    m = lgb.train(PARAMS, lgb.Dataset(X, y, categorical_feature=shot_features.CATEGORICAL), rounds)
    return m, rounds


def report(test, p, label):
    y = test.IsGoal.values
    out = {"model": label, "shots": int(len(y)), "goals": int(y.sum()), "xg": round(float(p.sum()), 1),
           "log_loss": round(log_loss(y, p), 5), "auc": round(roc_auc_score(y, p), 4)}
    by = pd.DataFrame({"st": strength_label(test).values, "y": y, "p": p}).groupby("st").agg(shots=("y", "size"), goals=("y", "sum"), xg=("p", "sum"))
    by["xg/goals"] = (by.xg / by.goals).round(3)
    return out, by.round(1)


def evaluate(fit_seasons, test_seasons):
    train, test = load(fit_seasons), load(test_seasons)
    m, rounds = fit(train)
    p = m.predict(shot_features.matrix(test))
    for label, pred in (("naive_v1", naive(test)), (f"lgb ({rounds} rounds)", p)):
        out, by = report(test, pred, label)
        print(out); print(by.to_string()); print()
    # calibration by predicted decile
    dec = pd.qcut(p, 10, labels=False, duplicates="drop")
    print(pd.DataFrame({"d": dec, "p": p, "y": test.IsGoal.values}).groupby("d").agg(mean_p=("p", "mean"), rate=("y", "mean"), n=("y", "size")).round(4).to_string())
    imp = pd.Series(m.feature_importance("gain"), index=shot_features.FEATURES).sort_values(ascending=False)
    print((imp / imp.sum()).round(3).to_string())


def final(fit_seasons):
    train = load(fit_seasons)
    m, rounds = fit(train)
    MODELS.mkdir(exist_ok=True)
    m.save_model(str(MODELS / "xg_v2.txt"))
    meta = {"version": "fit_v2", "fit_seasons": fit_seasons, "rounds": rounds, "params": PARAMS,
            "features": shot_features.FEATURES, "categorical": shot_features.CATEGORICAL,
            "shot_types": shot_features.SHOT_TYPES, "prev_types": shot_features.PREV_TYPES,
            "train_shots": int(len(train)), "train_goals": int(train.IsGoal.sum()),
            "train_xg": round(float(m.predict(shot_features.matrix(train)).sum()), 1)}
    (MODELS / "xg_v2.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    print(meta)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["extract", "evaluate", "final"])
    ap.add_argument("--fit", default="")
    ap.add_argument("--test", default="")
    a = ap.parse_args()
    if a.cmd == "extract":
        extract()
    elif a.cmd == "evaluate":
        evaluate(a.fit.split(","), a.test.split(","))
    else:
        final(a.fit.split(","))


if __name__ == "__main__":
    main()
