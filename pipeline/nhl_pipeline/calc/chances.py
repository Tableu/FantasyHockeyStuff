"""Per-shot scoring-chance, high-danger, rebound and rush flags for one game (plan
stat-verification, 2026-12-13). The definitions live in Fantasy Hockey AI/ShotModel/
shot_features.py (`danger`), loaded by path as calc.xg_model does, so a shot is described in
one place. NHL_CHANCES=1 turns them on in the on-ice, individual and goalie stats; on by default
since the cutover (2026-12-13); NHL_CHANCES=0 leaves the columns NULL, as they were before.
"""

import os

from nhl_pipeline.calc import xg_model


def enabled() -> bool:
    return os.environ.get("NHL_CHANCES", "1") == "1"


_cache: dict = {}


def for_game(cursor, game_id: int) -> dict:
    """{ShotID: (is_scoring_chance, is_high_danger, is_rebound, is_rush)} for every attempt.
    Kept for the last game asked about: the on-ice, individual and goalie stats each ask for the
    same game in turn."""
    if game_id in _cache:
        return _cache[game_id]
    _cache.clear()
    _cache[game_id] = result = _compute(cursor, game_id)
    return result


def _compute(cursor, game_id: int) -> dict:
    import pandas as pd

    features, _model = xg_model._load_fit_v2()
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
    if not rows:
        return {}
    shots = pd.DataFrame.from_records([tuple(r) for r in rows], columns=[c[0] for c in cursor.description])
    cursor.execute(
        "SELECT PlayID, GameID, PeriodNumber, PeriodTimeSeconds, EventType, TeamID, XCoordinate, YCoordinate "
        "FROM Game.Plays WHERE GameID = ?",
        game_id,
    )
    prow = cursor.fetchall()
    plays = pd.DataFrame.from_records([tuple(r) for r in prow], columns=[c[0] for c in cursor.description])
    f = features.chance_events(shots, plays)
    blocked = f["ShotID"].map(shots.set_index("ShotID")["IsBlocked"]).fillna(0).astype(int)
    value = features.danger(f["x"], f["abs_y"], f["rebound"], f["rush"], blocked)
    return {int(s): (bool(v >= 2), bool(v >= 3), bool(r), bool(u))
            for s, v, r, u in zip(f["ShotID"], value, f["rebound"], f["rush"])}
