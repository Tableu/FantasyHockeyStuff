"""Analytics.GoalieGameAdvancedStats -- SV%, xGA, GSAx per goalie per situation.

Shots against: NHL_GOALIE_SA=sog counts shots on goal only (goals + saves), the official
definition. The default "fenwick" is the original behaviour, which also counted missed shots as
saves: 2026-27 5v5 to Dec 12 it gave 33,528 shots against where Natural Stat Trick has 21,744
(plan stat-verification), inflating SV%. xGA stays on every unblocked attempt either way (missed
shots carry expected goals too, as NST's goalie xGA does). Kept behind the flag until the fix is
cut over with the retrained per-game models, which read goalie_sv_pct.
"""

import os

from nhl_pipeline import db
from nhl_pipeline.calc import chances, situation_resolver


def compute_and_store(cursor, game_id: int, xg_calc_version_id: int, unmapped_codes: set) -> None:
    cursor.execute("SELECT HomeTeamID, AwayTeamID FROM Game.Games WHERE GameID = ?", game_id)
    home_team_id, away_team_id = cursor.fetchone()
    # NHL_PRUNE_REMOVED=1: the game's rows are replaced whole, so a player/situation that no longer
    # has an event (a removed play, a changed on-ice rule) does not keep a stale row.
    if os.environ.get("NHL_PRUNE_REMOVED") == "1":
        cursor.execute("DELETE FROM Analytics.GoalieGameAdvancedStats WHERE GameID = ? AND CalculationVersionID = ?",
                       game_id, xg_calc_version_id)

    code_map = situation_resolver.load_situation_code_map(cursor)
    situations_by_strength = situation_resolver.load_situations_by_strength(cursor)
    all_situation_id = situation_resolver.get_all_situation_id(cursor)

    cursor.execute(
        """
        SELECT s.ShotID, s.TeamID, s.GoaliePlayerID, s.IsGoal, s.IsMissed, s.StrengthCode,
               ISNULL(xg.ExpectedGoals, 0) AS ExpectedGoals
        FROM Game.Shots s
        LEFT JOIN Analytics.ShotExpectedGoals xg
          ON xg.ShotID = s.ShotID AND xg.CalculationVersionID = ?
        WHERE s.GameID = ? AND s.GoaliePlayerID IS NOT NULL AND s.IsBlocked = 0
        """,
        xg_calc_version_id, game_id,
    )
    shots = cursor.fetchall()
    sog_only = os.environ.get("NHL_GOALIE_SA", "fenwick") == "sog"
    with_chances = chances.enabled()
    chance_by_shot = chances.for_game(cursor, game_id) if with_chances else {}

    accumulators: dict = {}
    for shot in shots:
        # The goalie belongs to whichever team is NOT credited with the shot.
        goalie_team_is_home = shot.TeamID != home_team_id
        situation_id = situation_resolver.resolve_situation_id(
            code_map, situations_by_strength, all_situation_id,
            shot.StrengthCode, goalie_team_is_home, unmapped_codes,
        )
        goalie_team_id = home_team_id if goalie_team_is_home else away_team_id

        for bucket in {situation_id, all_situation_id}:
            key = (shot.GoaliePlayerID, bucket)
            acc = accumulators.setdefault(
                key, {"team_id": goalie_team_id, "shots_against": 0, "saves": 0, "goals_against": 0, "xga": 0.0,
                      "hd_sa": 0, "hd_ga": 0, "reb_sa": 0, "reb_ga": 0, "rush_sa": 0, "rush_ga": 0}
            )
            acc["xga"] += float(shot.ExpectedGoals or 0)
            if sog_only and shot.IsMissed and not shot.IsGoal:
                continue
            acc["shots_against"] += 1
            if shot.IsGoal:
                acc["goals_against"] += 1
            else:
                acc["saves"] += 1
            # High-danger / rebound / rush shots against, on goal (NST's goalie columns).
            chance = chance_by_shot.get(shot.ShotID)
            if chance and not shot.IsMissed:
                _sc, hd, rebound, rush = chance
                acc["hd_sa"] += hd
                acc["hd_ga"] += hd and bool(shot.IsGoal)
                acc["reb_sa"] += rebound
                acc["reb_ga"] += rebound and bool(shot.IsGoal)
                acc["rush_sa"] += rush
                acc["rush_ga"] += rush and bool(shot.IsGoal)

    for (goalie_id, situation_id), acc in accumulators.items():
        shots_against = acc["shots_against"]
        save_pct = round(acc["saves"] / shots_against, 5) if shots_against else None
        xga = round(acc["xga"], 4)
        exp_save_pct = round(1 - xga / shots_against, 5) if shots_against else None
        gsax = round(xga - acc["goals_against"], 4)

        db.upsert(
            cursor, "Analytics.GoalieGameAdvancedStats",
            {
                "GameID": game_id, "GoaliePlayerID": goalie_id, "TeamID": acc["team_id"],
                "SituationID": situation_id, "CalculationVersionID": xg_calc_version_id,
            },
            {
                "ShotsAgainst": shots_against, "Saves": acc["saves"], "GoalsAgainst": acc["goals_against"],
                "SavePercentage": save_pct, "ExpectedGoalsAgainst": xga,
                "GoalsSavedAboveExpected": gsax, "ExpectedSavePercentage": exp_save_pct,
                **({"HighDangerShotsAgainst": acc["hd_sa"], "HighDangerGoalsAgainst": acc["hd_ga"],
                    "HighDangerSaves": acc["hd_sa"] - acc["hd_ga"],
                    "ReboundShotsAgainst": acc["reb_sa"], "ReboundGoalsAgainst": acc["reb_ga"],
                    "RushShotsAgainst": acc["rush_sa"], "RushGoalsAgainst": acc["rush_ga"]} if with_chances else {}),
            },
        )
