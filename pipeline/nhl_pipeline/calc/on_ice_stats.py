"""Analytics.PlayerGameOnIceStats -- Corsi/Fenwick/xG for every skater who was on the ice
for a shot attempt, per situation bucket (including the 'ALL' aggregate bucket).

Done in Python rather than a single T-SQL query: situation resolution is team-relative
(see calc.situation_resolver) and reusing that one implementation here avoids a second,
divergence-prone copy of the same logic in SQL. Game-scale data (~60-70 shot attempts,
~30 skaters) keeps this cheap even done in-memory once per game.
"""

import os

from nhl_pipeline import db
from nhl_pipeline.calc import chances, situation_resolver, situation_toi


def _new_accumulator(team_id):
    return {
        "team_id": team_id,
        "corsi_for": 0, "corsi_against": 0,
        "fenwick_for": 0, "fenwick_against": 0,
        "shots_for": 0, "shots_against": 0,
        "goals_for": 0, "goals_against": 0,
        "xg_for": 0.0, "xg_against": 0.0,
        "scf": 0, "sca": 0, "hdcf": 0, "hdca": 0,
    }


def _accumulate(acc, shot, is_for, chance=None):
    side = "for" if is_for else "against"
    acc[f"corsi_{side}"] += 1
    if chance is not None:
        acc["scf" if is_for else "sca"] += chance[0]
        acc["hdcf" if is_for else "hdca"] += chance[1]
    if not shot.IsBlocked:
        acc[f"fenwick_{side}"] += 1
        acc[f"xg_{side}"] += float(shot.ExpectedGoals or 0)
        if not shot.IsMissed:
            acc[f"shots_{side}"] += 1
        if shot.IsGoal:
            acc[f"goals_{side}"] += 1


def _pct(for_, against):
    total = for_ + against
    return round(for_ / total, 4) if total else None


def _finalize(acc, with_chances=False):
    on_ice_sh_pct = round(acc["goals_for"] / acc["shots_for"], 4) if acc["shots_for"] else None
    on_ice_sv_pct = round(1 - acc["goals_against"] / acc["shots_against"], 4) if acc["shots_against"] else None
    pdo = round(on_ice_sh_pct + on_ice_sv_pct, 4) if (on_ice_sh_pct is not None and on_ice_sv_pct is not None) else None
    return {
        "CorsiFor": acc["corsi_for"], "CorsiAgainst": acc["corsi_against"],
        "CorsiForPct": _pct(acc["corsi_for"], acc["corsi_against"]),
        "FenwickFor": acc["fenwick_for"], "FenwickAgainst": acc["fenwick_against"],
        "FenwickForPct": _pct(acc["fenwick_for"], acc["fenwick_against"]),
        "ShotsFor": acc["shots_for"], "ShotsAgainst": acc["shots_against"],
        "GoalsFor": acc["goals_for"], "GoalsAgainst": acc["goals_against"],
        "ExpectedGoalsFor": round(acc["xg_for"], 4), "ExpectedGoalsAgainst": round(acc["xg_against"], 4),
        "ExpectedGoalsPct": _pct(acc["xg_for"], acc["xg_against"]),
        "PDO": pdo, "OnIceShootingPct": on_ice_sh_pct, "OnIceSavePct": on_ice_sv_pct,
        **({"ScoringChancesFor": acc["scf"], "ScoringChancesAgainst": acc["sca"],
            "HighDangerChancesFor": acc["hdcf"], "HighDangerChancesAgainst": acc["hdca"]} if with_chances else {}),
    }


def compute_and_store(cursor, game_id: int, corsi_calc_version_id: int, xg_calc_version_id: int, unmapped_codes: set) -> None:
    cursor.execute("SELECT HomeTeamID, AwayTeamID FROM Game.Games WHERE GameID = ?", game_id)
    home_team_id, _away_team_id = cursor.fetchone()
    # NHL_PRUNE_REMOVED=1: the game's rows are replaced whole, so a player/situation that no longer
    # has an event (a removed play, a changed on-ice rule) does not keep a stale row.
    if os.environ.get("NHL_PRUNE_REMOVED", "1") == "1":
        cursor.execute("DELETE FROM Analytics.PlayerGameOnIceStats WHERE GameID = ? AND CalculationVersionID = ?",
                       game_id, corsi_calc_version_id)

    code_map = situation_resolver.load_situation_code_map(cursor)
    situations_by_strength = situation_resolver.load_situations_by_strength(cursor)
    all_situation_id = situation_resolver.get_all_situation_id(cursor)

    cursor.execute(
        """
        SELECT s.ShotID, s.TeamID, s.IsGoal, s.IsBlocked, s.IsMissed, s.StrengthCode,
               ISNULL(xg.ExpectedGoals, 0) AS ExpectedGoals
        FROM Game.Shots s
        LEFT JOIN Analytics.ShotExpectedGoals xg
          ON xg.ShotID = s.ShotID AND xg.CalculationVersionID = ?
        WHERE s.GameID = ?
        """,
        xg_calc_version_id, game_id,
    )
    shots_by_id = {r.ShotID: r for r in cursor.fetchall()}

    cursor.execute(
        """
        SELECT sh.ShotID, oip.PlayerID, oip.TeamID AS PlayerTeamID
        FROM Game.Shots sh
        JOIN Game.PlayOnIcePlayers oip ON oip.PlayID = sh.PlayID
        WHERE sh.GameID = ? AND oip.RoleCode = 'SKATER'
        """,
        game_id,
    )
    on_ice_rows = cursor.fetchall()
    with_chances = chances.enabled()
    chance_by_shot = chances.for_game(cursor, game_id) if with_chances else {}

    accumulators: dict = {}
    for row in on_ice_rows:
        shot = shots_by_id.get(row.ShotID)
        if shot is None:
            continue
        player_team_is_home = row.PlayerTeamID == home_team_id
        situation_id = situation_resolver.resolve_situation_id(
            code_map, situations_by_strength, all_situation_id,
            shot.StrengthCode, player_team_is_home, unmapped_codes,
        )
        is_for = shot.TeamID == row.PlayerTeamID

        for bucket in {situation_id, all_situation_id}:
            key = (row.PlayerID, bucket)
            acc = accumulators.setdefault(key, _new_accumulator(row.PlayerTeamID))
            _accumulate(acc, shot, is_for, chance_by_shot.get(row.ShotID) if with_chances else None)

    cursor.execute(
        "SELECT PlayerID, SUM(DurationSeconds) AS ToiSeconds FROM Game.Shifts WHERE GameID = ? GROUP BY PlayerID",
        game_id,
    )
    toi_all = {r.PlayerID: r.ToiSeconds for r in cursor.fetchall()}

    # NHL_ONICE_TOI=1 (plan stat-verification): ice time in every situation, from the shift charts
    # (calc.situation_toi), and a row for each situation a skater played even with no attempt in it.
    # On by default since 2026-12-13; NHL_ONICE_TOI=0: only the ALL row carries TOI, as before.
    toi_by_situation = {}
    if os.environ.get("NHL_ONICE_TOI", "1") == "1":
        for (player_id, team_id, situation_id), seconds in situation_toi.compute(cursor, game_id, situations_by_strength).items():
            toi_by_situation[(player_id, situation_id)] = seconds
            accumulators.setdefault((player_id, situation_id), _new_accumulator(team_id))
        for player_id, seconds in toi_all.items():
            if any(k[0] == player_id for k in toi_by_situation):
                accumulators.setdefault((player_id, all_situation_id), _new_accumulator(
                    next(acc["team_id"] for (p, _s), acc in accumulators.items() if p == player_id)))

    for (player_id, situation_id), acc in accumulators.items():
        values = _finalize(acc, with_chances)
        toi = toi_all.get(player_id) if situation_id == all_situation_id else toi_by_situation.get((player_id, situation_id))
        db.upsert(
            cursor, "Analytics.PlayerGameOnIceStats",
            {
                "GameID": game_id, "PlayerID": player_id, "TeamID": acc["team_id"],
                "SituationID": situation_id, "CalculationVersionID": corsi_calc_version_id,
            },
            {**values, "TimeOnIceSeconds": toi},
        )
