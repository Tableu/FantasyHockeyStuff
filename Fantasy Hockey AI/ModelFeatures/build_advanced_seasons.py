#!/usr/bin/env python
"""A season's advanced stats for the app's player page (plan: ~/.claude/plans/player-page.md), as the
sums its boxes and By season table are worked out from -- counts, not percentages, so a rate can be
changed without a rebuild. Four files under data/features/:

- `advanced_skaters_{season}.parquet`: one row per skater, regular season, summed across teams.
- `recent_skaters_{season}.parquet`: the same sums over each skater's last LAST_GAMES games, with
  the days of the first and last (`first_date`, `last_date`).
- `advanced_goalies_{season}.parquet`: one row per goalie per game he played (the game log shows
  xGA by game). `xga` is the model's own; build_player_advanced.py, which turns both files into what
  the page shows, scales it so a season's xGA equals its goals.
- `strength_toi_{season}.parquet`: one row per skater per game, his power-play and short-handed
  seconds, for the page's game log.

Power-play and short-handed time come from the on-ice stats, which count the skaters on the ice each
second. The box scores' (Stats.PlayerGameStats, calc/strength_toi.py) run a power play on to the next
play after it ends, so the next unit is given time it did not have: 8% too much over the league.

Play-by-play and shifts start in 2023-24, so that is the first season. Past seasons do not change:
they are built once, on the PC, whose database holds them whole (the server's keeps this season's
only, Server/db_seed.py). This season's is rebuilt nightly (Server/scheduled.py); before its first
game there is nothing to build, which is not an error: a failing step would stop the nightly.

    python build_advanced_seasons.py --season 2023-24 --season 2024-25 --season 2025-26
"""

import argparse
import logging

import numpy as np
import pandas as pd

import nhlstats_db
import paths
from features import extract

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("advanced-seasons")

REGULAR_SEASON = "2"
LAST_GAMES = 10
POWER_PLAY = "3, 7, 11"             # 5v4, 5v3, 4v3
# Reference.Situations with a skater more than the other side, and with one fewer, on a penalty: the
# first's skaters on the ice (6 = the goalie pulled on the power play). 6v5 is not a power play.
POWER_PLAY_SKATERS = {3: 5, 7: 5, 11: 4, 13: 6, 15: 6}
SHORT_HANDED = "4, 8, 12, 14, 16"
FIVE_ON_FIVE = "1551"               # Game.Plays.StrengthCode
BLUE_LINE = 26                      # a faceoff further out than this is in an end zone
# The active version only: a replaced one can be kept beside it for a rollback. The skater tables'
# rows are keyed by the Corsi version, the goalies' by the xG one.
ACTIVE = "(SELECT CalculationVersionID FROM Analytics.CalculationVersions WHERE MetricCode = '{}' AND IsActive = 1)"


def fetch(cursor, sql: str, season_id: int) -> pd.DataFrame:
    cursor.execute(sql, season_id, REGULAR_SEASON)
    return pd.DataFrame.from_records([tuple(r) for r in cursor.fetchall()],
                                     columns=[c[0] for c in cursor.description])


def skater_games(cursor, season_id: int) -> pd.DataFrame:
    """One row per skater per game he played."""
    games = fetch(cursor, """
        SELECT p.GameID AS game_id, g.GameDate AS game_date, p.PlayerID AS player_id, p.TeamID AS team_id,
               p.PositionCode AS position,
               p.Goals AS goals, p.Assists AS assists,
               COALESCE(p.PowerPlayGoals, 0) + COALESCE(p.PowerPlayAssists, 0) AS ppp,
               COALESCE(p.ShortHandedGoals, 0) + COALESCE(p.ShortHandedAssists, 0) AS shp,
               p.Shots AS shots, p.Hits AS hits, p.Blocks AS blocks, p.PenaltyMinutes AS pim,
               p.TimeOnIceSeconds AS toi
        FROM Stats.PlayerGameStats p JOIN Game.Games g ON g.GameID = p.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND p.PositionCode <> 'G' AND p.TimeOnIceSeconds > 0""", season_id)
    individual = fetch(cursor, f"""
        SELECT a.GameID AS game_id, a.PlayerID AS player_id, a.IndividualCorsiFor AS attempts,
               a.IndividualScoringChances AS chances, a.IndividualHighDangerChances AS high_danger,
               a.IndividualExpectedGoals AS ixg
        FROM Analytics.PlayerGameAdvancedStats a JOIN Game.Games g ON g.GameID = a.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND a.SituationID = {extract.SITUATION_ALL}
          AND a.CalculationVersionID = {ACTIVE.format('CORSI')}""", season_id)
    on_ice = fetch(cursor, f"""
        SELECT o.GameID AS game_id, o.PlayerID AS player_id,
               {on_ice_sum('TimeOnIceSeconds', extract.SITUATION_5V5)} AS toi_5v5,
               {on_ice_sum('TimeOnIceSeconds', ", ".join(map(str, POWER_PLAY_SKATERS)))} AS pp_toi,
               {on_ice_sum('TimeOnIceSeconds', SHORT_HANDED)} AS sh_toi,
               {" + ".join(f"COALESCE({on_ice_sum('TimeOnIceSeconds', s)}, 0) / {n}"
                           for s, n in POWER_PLAY_SKATERS.items())} AS pp_part,
               {on_ice_sum('CorsiFor', extract.SITUATION_5V5)} AS cf_5v5,
               {on_ice_sum('CorsiAgainst', extract.SITUATION_5V5)} AS ca_5v5,
               {on_ice_sum('GoalsFor', extract.SITUATION_5V5)} AS gf_5v5,
               {on_ice_sum('GoalsAgainst', extract.SITUATION_5V5)} AS ga_5v5,
               {on_ice_sum('ShotsFor', extract.SITUATION_5V5)} AS sf_5v5,
               {on_ice_sum('ShotsAgainst', extract.SITUATION_5V5)} AS sa_5v5,
               {on_ice_sum('ExpectedGoalsFor', extract.SITUATION_5V5)} AS xgf_5v5,
               {on_ice_sum('ExpectedGoalsAgainst', extract.SITUATION_5V5)} AS xga_5v5,
               {on_ice_sum('GoalsFor', extract.SITUATION_ALL)} AS gf_all,
               {on_ice_sum('ExpectedGoalsFor', extract.SITUATION_ALL)} AS xgf_all,
               {on_ice_sum('ExpectedGoalsFor', POWER_PLAY)} AS xgf_pp
        FROM Analytics.PlayerGameOnIceStats o JOIN Game.Games g ON g.GameID = o.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND o.CalculationVersionID = {ACTIVE.format('CORSI')}
        GROUP BY o.GameID, o.PlayerID""", season_id)
    key = ["game_id", "player_id"]
    for part in (individual, on_ice, zone_starts(cursor, season_id)):
        games = games.merge(part, on=key, how="left", validate="1:1")
    counts = [c for c in games if c not in (*key, "game_date", "team_id", "position")]
    # No analytics row = no events in that situation, not unknown (features/extract.py).
    games[counts] = games[counts].apply(pd.to_numeric).fillna(0).astype(float)
    # The team's power-play time: each second split over the skaters on for it, added up again.
    games["team_pp_toi"] = games.groupby(["game_id", "team_id"])["pp_part"].transform("sum")
    return games.drop(columns="pp_part")


def on_ice_sum(column: str, situations) -> str:
    return f"SUM(CASE WHEN o.SituationID IN ({situations}) THEN 1.0 * o.{column} END)"


def zone_starts(cursor, season_id: int) -> pd.DataFrame:
    """Shifts that begin on a 5v5 faceoff in the offensive / defensive zone, per skater per game.
    Not extract.zone_starts, a model feature: that one counts every faceoff he is on for, at any
    strength. The side a team attacks is where its own unblocked shots of the period were (a blocked
    shot's event team is the blocker's)."""
    faceoffs = fetch(cursor, f"""
        SELECT p.GameID AS game_id, p.PeriodNumber AS period, p.PeriodTimeSeconds AS t, p.XCoordinate AS x
        FROM Game.Plays p JOIN Game.Games g ON g.GameID = p.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND p.EventType = 'faceoff'
          AND p.StrengthCode = '{FIVE_ON_FIVE}' AND p.XCoordinate IS NOT NULL
        ORDER BY p.PlayID""", season_id)
    shots = fetch(cursor, f"""
        SELECT p.GameID AS game_id, p.TeamID AS team_id, p.PeriodNumber AS period, p.XCoordinate AS shot_x
        FROM Game.Plays p JOIN Game.Games g ON g.GameID = p.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND p.XCoordinate IS NOT NULL
          AND p.EventType IN ({", ".join(f"'{e}'" for e in extract.SHOT_EVENTS)})""", season_id)
    shifts = fetch(cursor, """
        SELECT DISTINCT s.GameID AS game_id, s.PlayerID AS player_id, s.TeamID AS team_id,
               s.PeriodNumber AS period, s.ShiftStartSeconds AS t
        FROM Game.Shifts s JOIN Game.Games g ON g.GameID = s.GameID
        WHERE g.SeasonID = ? AND g.GameType = ?""", season_id)
    shots["shot_x"] = shots["shot_x"].astype(float)
    side = np.sign(shots.groupby(["game_id", "team_id", "period"])["shot_x"].median()).rename("side").reset_index()
    # Two faceoffs in one second (the first blown dead): the later one stands.
    faceoffs = faceoffs.drop_duplicates(["game_id", "period", "t"], keep="last")
    starts = (shifts.merge(faceoffs, on=["game_id", "period", "t"])
              .merge(side, on=["game_id", "team_id", "period"]))
    zone = starts["x"].astype(float) * starts["side"]
    return (starts.assign(oz_starts=zone > BLUE_LINE, dz_starts=zone < -BLUE_LINE)
            .groupby(["game_id", "player_id"], as_index=False)[["oz_starts", "dz_starts"]].sum())


def skater_season(games: pd.DataFrame) -> pd.DataFrame:
    counts = [c for c in games if c not in ("game_id", "game_date", "player_id", "team_id", "position")]
    by_player = games.sort_values("game_id").groupby("player_id")
    table = by_player[counts].sum()
    table.insert(0, "gp", by_player.size())
    table.insert(0, "position", by_player["position"].last())
    return table.reset_index()


def recent_skaters(games: pd.DataFrame) -> pd.DataFrame:
    """The sums over each skater's last LAST_GAMES games, by date: a postponed game keeps its low id."""
    last = games.sort_values(["game_date", "game_id"]).groupby("player_id").tail(LAST_GAMES)
    days = last.groupby("player_id")["game_date"].agg(first_date="min", last_date="max")
    return skater_season(last).merge(days, left_on="player_id", right_index=True)


def goalie_games(cursor, season_id: int) -> pd.DataFrame:
    """One row per goalie per game he played, with his team's goals (the scoreboard's)."""
    return fetch(cursor, f"""
        SELECT p.GameID AS game_id, g.GameDate AS game_date, p.PlayerID AS player_id, p.TeamID AS team_id,
               COALESCE(p.IsStarter, 0) AS is_starter, p.Decision AS decision, p.TimeOnIceSeconds AS toi,
               p.ShotsAgainst AS shots_against, p.Saves AS saves, p.GoalsAgainst AS goals_against,
               CASE WHEN p.TeamID = g.HomeTeamID THEN g.HomeScore ELSE g.AwayScore END AS team_score,
               CAST(COALESCE(a.ExpectedGoalsAgainst, 0) AS FLOAT) AS xga,      -- no row: no shots faced
               COALESCE(a.HighDangerShotsAgainst, 0) AS high_danger_shots,
               COALESCE(a.HighDangerGoalsAgainst, 0) AS high_danger_goals,
               COALESCE(b.ShotsAgainst, 0) AS shots_5v5, COALESCE(b.GoalsAgainst, 0) AS goals_5v5
        FROM Stats.PlayerGameStats p
        JOIN Game.Games g ON g.GameID = p.GameID
        LEFT JOIN Analytics.GoalieGameAdvancedStats a ON a.GameID = p.GameID AND a.GoaliePlayerID = p.PlayerID
             AND a.SituationID = {extract.SITUATION_ALL} AND a.CalculationVersionID = {ACTIVE.format('XG')}
        LEFT JOIN Analytics.GoalieGameAdvancedStats b ON b.GameID = p.GameID AND b.GoaliePlayerID = p.PlayerID
             AND b.SituationID = {extract.SITUATION_5V5} AND b.CalculationVersionID = {ACTIVE.format('XG')}
        WHERE g.SeasonID = ? AND g.GameType = ? AND p.PositionCode = 'G' AND p.TimeOnIceSeconds > 0
        ORDER BY g.GameDate, p.GameID, p.TeamID, p.PlayerID""", season_id)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--season", action="append", required=True, help="Season display name; repeat for several")
    args = parser.parse_args()
    cursor = nhlstats_db.connect().cursor()
    out = paths.ensure(paths.FEATURES_DIR)
    for season, season_id in extract.season_ids_for(cursor, args.season).items():
        games = skater_games(cursor, season_id)
        if games.empty:
            log.warning("%s: no regular-season games yet, nothing written", season)
            continue
        # A season trimmed from this database would write zeros that read as a player with no chances.
        if not games["cf_5v5"].sum():
            raise SystemExit(f"{season}: no on-ice stats in this database -- build it on the PC's")
        skaters, goalies = skater_season(games), goalie_games(cursor, season_id)
        paths.write_parquet(skaters, out / f"advanced_skaters_{season}.parquet")
        paths.write_parquet(recent_skaters(games), out / f"recent_skaters_{season}.parquet")
        paths.write_parquet(goalies, out / f"advanced_goalies_{season}.parquet")
        paths.write_parquet(games[["player_id", "game_id", "pp_toi", "sh_toi"]], out / f"strength_toi_{season}.parquet")
        log.info("%s: %d skaters, %d goalie games -> %s", season, len(skaters), len(goalies), out)


if __name__ == "__main__":
    main()
