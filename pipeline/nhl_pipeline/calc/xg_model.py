"""Expected goals per unblocked shot, by the active XG CalculationVersion's VersionName:

naive_v1 -- a flat probability lookup by shot type + distance bucket. Not fit to any real data:
    a deliberate placeholder per the agreed V1 scope. Against Natural Stat Trick (2026-27 to
    Dec 12) its 5v5 xG ran 18% above actual goals and its other-strength xG 27% below.
fit_v2 -- the LightGBM model fitted by Fantasy Hockey AI/ShotModel/train_xg.py (2023-24..2025-26
    regular season + playoffs; AUC .789 / log loss .218 on 2025-26 when fit without it, vs .660 /
    .253 for naive_v1). Its features come from ShotModel/shot_features.py, loaded here by path so
    training and scoring describe a shot the same way; the model file is ShotModel/models/xg_v2.txt.

Which one runs is the database's choice (Analytics.CalculationVersions, one active per metric), so
a scratch copy can run fit_v2 while the live database stays on naive_v1 (plan stat-verification).
"""

import importlib.util
from pathlib import Path

from nhl_pipeline import db

SHOT_MODEL_DIR = Path(__file__).resolve().parents[3] / "Fantasy Hockey AI" / "ShotModel"
_fit_v2 = {}

_DISTANCE_BUCKETS = ((10, 0.18), (20, 0.12), (30, 0.07), (45, 0.04), (float("inf"), 0.02))

_TYPE_MULTIPLIER = {
    "tip-in": 1.4, "deflected": 1.4, "wrist": 1.0, "snap": 1.0,
    "slap": 0.85, "backhand": 0.9, "wrap-around": 0.8,
}


def naive_expected_goals(shot_type, distance_feet) -> float:
    if distance_feet is None:
        distance_feet = 30.0
    base = next(prob for threshold, prob in _DISTANCE_BUCKETS if distance_feet < threshold)
    multiplier = _TYPE_MULTIPLIER.get(shot_type, 1.0)
    return round(min(base * multiplier, 0.95), 8)


def run_xg_for_game(cursor, game_id: int, calc_version_id: int) -> None:
    name = db.fetch_scalar(
        cursor, "SELECT VersionName FROM Analytics.CalculationVersions WHERE CalculationVersionID = ?", calc_version_id
    )
    if name == "fit_v2":
        _run_fit_v2(cursor, game_id, calc_version_id)
        return
    cursor.execute(
        "SELECT ShotID, ShotType, DistanceFeet FROM Game.Shots WHERE GameID = ? AND IsBlocked = 0",
        game_id,
    )
    for row in cursor.fetchall():
        xg = naive_expected_goals(row.ShotType, row.DistanceFeet)
        db.upsert(
            cursor, "Analytics.ShotExpectedGoals",
            {"ShotID": row.ShotID, "CalculationVersionID": calc_version_id},
            {"ExpectedGoals": xg},
        )


def _load_fit_v2():
    if not _fit_v2:
        import lightgbm as lgb
        spec = importlib.util.spec_from_file_location("shot_features", SHOT_MODEL_DIR / "shot_features.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _fit_v2["features"] = module
        _fit_v2["model"] = lgb.Booster(model_file=str(SHOT_MODEL_DIR / "models" / "xg_v2.txt"))
    return _fit_v2["features"], _fit_v2["model"]


def _run_fit_v2(cursor, game_id: int, calc_version_id: int) -> None:
    import pandas as pd

    features, model = _load_fit_v2()
    cursor.execute(
        """
        SELECT s.ShotID, s.PlayID, s.GameID, s.TeamID, g.HomeTeamID, s.PeriodNumber, s.PeriodTimeSeconds,
               s.ShotType, s.XCoordinate, s.YCoordinate, s.DistanceFeet, s.AngleDegrees, s.StrengthCode,
               CAST(s.IsBlocked AS INT) AS IsBlocked
        FROM Game.Shots s JOIN Game.Games g ON g.GameID = s.GameID
        WHERE s.GameID = ?
        """,
        game_id,
    )
    rows = cursor.fetchall()
    shot_cols = [c[0] for c in cursor.description]
    cursor.execute("DELETE FROM Analytics.ShotExpectedGoals WHERE CalculationVersionID = ? AND ShotID IN "
                   "(SELECT ShotID FROM Game.Shots WHERE GameID = ?)", calc_version_id, game_id)
    if not rows:
        return
    shots = pd.DataFrame.from_records([tuple(r) for r in rows], columns=shot_cols)
    cursor.execute(
        "SELECT PlayID, GameID, PeriodNumber, PeriodTimeSeconds, EventType, TeamID, XCoordinate, YCoordinate "
        "FROM Game.Plays WHERE GameID = ?",
        game_id,
    )
    prow = cursor.fetchall()
    plays = pd.DataFrame.from_records([tuple(r) for r in prow], columns=[c[0] for c in cursor.description])
    built = features.build(shots, plays)
    if built.empty:
        return
    xg = model.predict(features.matrix(built))
    cursor.fast_executemany = True
    cursor.executemany(
        "INSERT INTO Analytics.ShotExpectedGoals (ShotID, CalculationVersionID, ExpectedGoals) VALUES (?, ?, ?)",
        [(int(s), calc_version_id, round(float(p), 8)) for s, p in zip(built["ShotID"], xg)],
    )
    cursor.fast_executemany = False
