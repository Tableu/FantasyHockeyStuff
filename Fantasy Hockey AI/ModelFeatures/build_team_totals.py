#!/usr/bin/env python
"""The team page's numbers (plan: ~/.claude/plans/team-page.md), under data/features/:

- `team_totals_{season}.parquet`: one row per team per regular-season game, as sums -- its goals,
  shots, expected goals and chances, its 5v5 play, its power play, its goalies, and its box line
  apart for forwards (`f_`), defensemen (`d_`) and its starting goalie (`g_`). What a team gave up is
  its opponent's row of the same game; the server prices the f_ / d_ / g_ stats in a league's own
  scoring for the fantasy points a team allows.
- `team_advanced.parquet`: what the Advanced tab shows, one row per team per season, and one more
  for each team's last LAST_GAMES games this season (`span` "season" / "last10"): the STATS and
  `{stat}_rank` among the teams, 1 = best (most, for a stat with no better end).

A team's 5v5 counts are its skaters' on-ice counts over five. Power-play time is the on-ice
stats', not the box scores', which run 8% long (build_advanced_seasons.py); a team is short-handed
while the other has a power play. Goals leave out the shootout. A game whose power-play chances
could not be read (build_power_play_chances.py, which runs before this) is left out of PP% and PK%
alone.

Play-by-play starts in 2023-24. Past seasons are built once, on the PC, whose database holds them
whole (the server's keeps this season's only); this season's nightly.

    python build_team_totals.py --season 2023-24 --season 2024-25 --season 2025-26
"""

import argparse
import logging

import numpy as np
import pandas as pd

import nhlstats_db
import paths
from build_advanced_seasons import ACTIVE, POWER_PLAY_SKATERS, fetch, on_ice_sum
from features import extract

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("team-totals")

LAST_GAMES = 10
KEY = ["game_id", "team_id"]
BOX = ["goals", "assists", "plus_minus", "ppg", "ppp", "shg", "shp", "shots", "hits", "blocks", "pim", "fow", "fol",
       "takeaways", "giveaways"]
GOALIE = ["wins", "losses", "ot_losses", "shutouts", "shots_against", "saves", "goals_against"]
ON_ICE = {"cf": "CorsiFor", "ca": "CorsiAgainst", "gf": "GoalsFor", "ga": "GoalsAgainst", "sf": "ShotsFor",
          "sa": "ShotsAgainst", "xgf": "ExpectedGoalsFor", "xga": "ExpectedGoalsAgainst",
          "hdf": "HighDangerChancesFor", "hda": "HighDangerChancesAgainst"}

# Fewer is better (or, for times short-handed, less often): 1st = the lowest.
LOW = {"goals_against_pg", "xga_pg", "shots_against_pg", "high_danger_against_pg", "pk_ga_60", "pk_xga_60", "pk_opps_pg"}


def on_ice_games(cursor, season_id: int) -> pd.DataFrame:
    """A team's 5v5 counts and its power-play seconds, from its skaters' (each second of a 5v4 is
    on five of them)."""
    parts = " + ".join(f"COALESCE({on_ice_sum('TimeOnIceSeconds', s)}, 0) / {n}" for s, n in POWER_PLAY_SKATERS.items())
    counts = ",\n               ".join(f"{on_ice_sum(column, extract.SITUATION_5V5)} / 5 AS {name}_5v5"
                                       for name, column in ON_ICE.items())
    return fetch(cursor, f"""
        SELECT o.GameID AS game_id, o.TeamID AS team_id, {parts} AS pp_toi,
               {counts}
        FROM Analytics.PlayerGameOnIceStats o JOIN Game.Games g ON g.GameID = o.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND o.CalculationVersionID = {ACTIVE.format('CORSI')}
        GROUP BY o.GameID, o.TeamID""", season_id)


def shot_games(cursor, season_id: int) -> pd.DataFrame:
    """A team's expected goals, high-danger chances and attempts, and its power play's xG."""
    power_play = ", ".join(map(str, POWER_PLAY_SKATERS))
    of = lambda column, where: f"SUM(CASE WHEN a.SituationID {where} THEN 1.0 * a.{column} END)"
    everything = f"= {extract.SITUATION_ALL}"
    return fetch(cursor, f"""
        SELECT a.GameID AS game_id, a.TeamID AS team_id,
               {of('IndividualExpectedGoals', everything)} AS xg,
               {of('IndividualHighDangerChances', everything)} AS high_danger,
               {of('IndividualCorsiFor', everything)} AS attempts,
               {of('IndividualExpectedGoals', f'IN ({power_play})')} AS pp_xg
        FROM Analytics.PlayerGameAdvancedStats a JOIN Game.Games g ON g.GameID = a.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND a.CalculationVersionID = {ACTIVE.format('CORSI')}
        GROUP BY a.GameID, a.TeamID""", season_id)


def box_games(cursor, season_id: int) -> pd.DataFrame:
    """A team's box line, and its forwards' and defensemen's apart."""
    skaters = fetch(cursor, """
        SELECT p.GameID AS game_id, p.TeamID AS team_id, CASE WHEN p.PositionCode = 'D' THEN 'd' ELSE 'f' END AS side,
               p.Goals AS goals, p.Assists AS assists, COALESCE(p.PlusMinus, 0) AS plus_minus,
               COALESCE(p.PowerPlayGoals, 0) AS ppg, COALESCE(p.PowerPlayGoals, 0) + COALESCE(p.PowerPlayAssists, 0) AS ppp,
               COALESCE(p.ShortHandedGoals, 0) AS shg,
               COALESCE(p.ShortHandedGoals, 0) + COALESCE(p.ShortHandedAssists, 0) AS shp,
               p.Shots AS shots, p.Hits AS hits, p.Blocks AS blocks, p.PenaltyMinutes AS pim,
               COALESCE(p.FaceoffWins, 0) AS fow, COALESCE(p.FaceoffLosses, 0) AS fol,
               COALESCE(p.Takeaways, 0) AS takeaways, COALESCE(p.Giveaways, 0) AS giveaways
        FROM Stats.PlayerGameStats p JOIN Game.Games g ON g.GameID = p.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND p.PositionCode <> 'G' AND p.TimeOnIceSeconds > 0""", season_id)
    skaters[BOX] = skaters[BOX].apply(pd.to_numeric).astype(float)
    whole = skaters.groupby(KEY)[BOX].sum()
    sides = [skaters[skaters["side"] == s].groupby(KEY)[BOX].sum().add_prefix(f"{s}_") for s in ("f", "d")]
    return pd.concat([whole, *sides], axis=1).reset_index()


def goalie_games(cursor, season_id: int, starts: pd.DataFrame) -> pd.DataFrame:
    """The shots, goals and expected goals of all a team's goalies that game, and its starter's line."""
    xga = fetch(cursor, f"""
        SELECT a.GameID AS game_id, a.TeamID AS team_id, SUM(CAST(a.ExpectedGoalsAgainst AS FLOAT)) AS goalie_xga
        FROM Analytics.GoalieGameAdvancedStats a JOIN Game.Games g ON g.GameID = a.GameID
        WHERE g.SeasonID = ? AND g.GameType = ? AND a.SituationID = {extract.SITUATION_ALL}
          AND a.CalculationVersionID = {ACTIVE.format('XG')}
        GROUP BY a.GameID, a.TeamID""", season_id)
    played = starts[starts["appeared"]]
    everyone = (played.groupby(KEY)[["shots_against", "saves", "goals_against"]].sum()
                .add_prefix("goalie_").reset_index())
    starter = played[played["is_starter"].astype(bool)].drop_duplicates(KEY)[[*KEY, "player_id", *GOALIE]]
    starter = starter.rename(columns={"player_id": "starter_id", **{c: f"g_{c}" for c in GOALIE}})
    return everyone.merge(xga, on=KEY, how="left").merge(starter, on=KEY, how="left", validate="1:1")


def season_games(cursor, season_id: int, starts: pd.DataFrame, chances: pd.DataFrame) -> pd.DataFrame:
    """One row per team per game; `opp_*` nowhere: join the opponent's row (`against`)."""
    games = fetch(cursor, """
        SELECT g.GameID AS game_id, g.NHLGameID AS nhl_game_id, g.GameDate AS game_date, g.HomeTeamID AS home_id,
               g.AwayTeamID AS away_id, g.HomeScore AS home_score, g.AwayScore AS away_score,
               g.LastPeriodType AS last_period,
               CASE WHEN g.LastPeriodType = 'OT' AND EXISTS (
                   SELECT 1 FROM Game.Goals q WHERE q.GameID = g.GameID AND q.PeriodNumber > 3 AND q.IsEmptyNet = 1)
                   THEN 1 ELSE 0 END AS ot_empty_net
        FROM Game.Games g WHERE g.SeasonID = ? AND g.GameType = ? AND g.HomeScore IS NOT NULL""", season_id)
    if games.empty:
        return games
    games = games.merge(chances, on="nhl_game_id", how="left", validate="1:1")
    sides = []
    for us, them in (("home", "away"), ("away", "home")):
        sides.append(pd.DataFrame({
            "game_id": games["game_id"], "nhl_game_id": games["nhl_game_id"], "game_date": pd.to_datetime(games["game_date"]),
            "team_id": games[f"{us}_id"], "opp_id": games[f"{them}_id"], "is_home": us == "home",
            "score": games[f"{us}_score"], "opp_score": games[f"{them}_score"], "last_period": games["last_period"],
            "ot_empty_net": games["ot_empty_net"].astype(bool),
            "pp_goals_feed": games[f"{us}_goals"], "pp_chances": games[f"{us}_chances"]}))
    table = pd.concat(sides, ignore_index=True)
    table["result"] = results(table)
    for part in (box_games(cursor, season_id), shot_games(cursor, season_id), on_ice_games(cursor, season_id),
                 goalie_games(cursor, season_id, starts)):
        numbers = [c for c in part if c not in KEY]
        part[numbers] = part[numbers].apply(pd.to_numeric).astype(float)
        table = table.merge(part, on=KEY, how="left", validate="1:1")
    table["pp_xg"] = table["pp_xg"].where(table["pp_xg"].notna() | table["xg"].isna(), 0.0)    # no power-play shot
    return table.sort_values(["game_date", "nhl_game_id", "is_home"], ignore_index=True)


def results(table: pd.DataFrame) -> np.ndarray:
    """W, L or OTL. A team that pulls its goalie in overtime and is scored on gives up the point
    for the overtime loss: a plain loss. Once in 2023-24 to 2025-26, Minnesota on 2024-03-30."""
    no_point = (table["last_period"] == "REG") | table["ot_empty_net"]
    return np.where(table["score"] > table["opp_score"], "W", np.where(no_point, "L", "OTL"))


def against(table: pd.DataFrame) -> pd.DataFrame:
    """The table with each row's opponent beside it, its columns `opp_{column}`."""
    numbers = [c for c in table.select_dtypes("number") if c not in (*KEY, "nhl_game_id", "opp_id", "score", "opp_score")]
    other = table[[*KEY, *numbers]].rename(columns={"team_id": "opp_id", **{c: f"opp_{c}" for c in numbers}})
    return table.merge(other, on=["game_id", "opp_id"], how="left", validate="1:1")


def rates(rows: pd.DataFrame) -> pd.DataFrame:
    """The Advanced tab's stats, one row per team, from its games (`against`'s rows)."""
    by_team = rows.groupby("team_id")
    s, gp = by_team.sum(numeric_only=True), by_team.size()
    known = rows[rows["pp_chances"].notna() & rows["opp_pp_chances"].notna()].groupby("team_id").sum(numeric_only=True)
    known = known.reindex(s.index)
    share = lambda ours, theirs: 100 * ours / (ours + theirs)
    t = pd.DataFrame({
        "gp": gp, "wins": by_team["result"].apply(lambda r: (r == "W").sum()),
        "losses": by_team["result"].apply(lambda r: (r == "L").sum()),
        "ot_losses": by_team["result"].apply(lambda r: (r == "OTL").sum())})
    t["points"] = 2 * t["wins"] + t["ot_losses"]
    t["cf_pct"] = share(s["cf_5v5"], s["ca_5v5"])
    t["xg_pct"] = share(s["xgf_5v5"], s["xga_5v5"])
    t["high_danger_pct"] = share(s["hdf_5v5"], s["hda_5v5"])
    t["gf_pct"] = share(s["gf_5v5"], s["ga_5v5"])
    for name, column in (("goals", "goals"), ("xg", "xg"), ("shots", "shots"), ("high_danger", "high_danger")):
        t[f"{name}_pg"] = s[column] / gp
    t["goals_against_pg"], t["xga_pg"] = s["opp_goals"] / gp, s["opp_xg"] / gp
    t["shots_against_pg"], t["high_danger_against_pg"] = s["opp_shots"] / gp, s["opp_high_danger"] / gp
    t["pp_pct"] = 100 * known["pp_goals_feed"] / known["pp_chances"]
    t["pp_goals_60"], t["pp_xg_60"] = 3600 * s["ppg"] / s["pp_toi"], 3600 * s["pp_xg"] / s["pp_toi"]
    known_gp = rows[rows["pp_chances"].notna()].groupby("team_id").size().reindex(s.index)
    t["pp_opps_pg"], t["pp_opps"] = known["pp_chances"] / known_gp, known["pp_chances"]
    t["pp_goals"] = known["pp_goals_feed"]
    t["pk_pct"] = 100 * (1 - known["opp_pp_goals_feed"] / known["opp_pp_chances"])
    t["pk_ga_60"], t["pk_xga_60"] = 3600 * s["opp_ppg"] / s["opp_pp_toi"], 3600 * s["opp_pp_xg"] / s["opp_pp_toi"]
    t["pk_opps_pg"], t["pk_opps"] = known["opp_pp_chances"] / known_gp, known["opp_pp_chances"]
    t["pk_goals_against"] = known["opp_pp_goals_feed"]
    t["sv_pct"] = s["goalie_saves"] / s["goalie_shots_against"]
    # The model's xGA scaled so the league's equals its goals over the same games, as the players'.
    t["gsax"] = s["goalie_xga"] * s["goalie_goals_against"].sum() / s["goalie_xga"].sum() - s["goalie_goals_against"]
    t["goals_minus_xg"] = s["goals"] - s["xg"]
    t["sh_pct_5v5"] = 100 * s["gf_5v5"] / s["sf_5v5"]
    t["sv_pct_5v5"] = 1 - s["ga_5v5"] / s["sa_5v5"]
    t["pdo"] = 10 * t["sh_pct_5v5"] + 1000 * t["sv_pct_5v5"]
    for name in ("hits", "blocks", "pim"):
        t[f"{name}_pg"] = s[name] / gp
    return t.replace([np.inf, -np.inf], np.nan)


def ranked(stats: pd.DataFrame) -> pd.DataFrame:
    """The stats with `{stat}_rank`: 1 = best, ties share the better place."""
    shown = [c for c in stats if c not in ("gp", "wins", "losses", "ot_losses", "pp_opps", "pp_goals", "pk_opps", "pk_goals_against")]
    ranks = pd.DataFrame({f"{c}_rank": stats[c].rank(method="min", ascending=c in LOW) for c in shown})
    return pd.concat([stats, ranks], axis=1)


def advanced(seasons: dict) -> pd.DataFrame:
    """team_advanced: {season: its team_totals} as rates and ranks, the newest season's last games too."""
    tables = []
    for season, table in seasons.items():
        rows = against(table)
        spans = {"season": rows}
        if season == max(seasons):
            spans["last10"] = rows.groupby("team_id").tail(LAST_GAMES)      # the table is in date order
        for span, part in spans.items():
            tables.append(ranked(rates(part)).reset_index().assign(season=season, span=span))
    return pd.concat(tables, ignore_index=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--season", action="append", required=True, help="Season display name; repeat for several")
    args = parser.parse_args()
    cursor = nhlstats_db.connect().cursor()
    out = paths.ensure(paths.FEATURES_DIR)
    path = out / "power_play_chances.parquet"
    chances = pd.read_parquet(path) if path.exists() else pd.DataFrame(
        columns=["nhl_game_id", "away_goals", "away_chances", "home_goals", "home_chances"])
    for season, season_id in extract.season_ids_for(cursor, args.season).items():
        starts = out / f"goalie_starts_{season}.parquet"
        table = season_games(cursor, season_id, pd.read_parquet(starts), chances) if starts.exists() else pd.DataFrame()
        if table.empty:
            log.warning("%s: no regular-season games yet, nothing written", season)
            continue
        # A season trimmed from this database would write blanks over a good file.
        if not table["cf_5v5"].sum():
            raise SystemExit(f"{season}: no on-ice stats in this database -- build it on the PC's")
        paths.write_parquet(table, out / f"team_totals_{season}.parquet")
        log.info("%s: %d team games, %d without power-play chances", season, len(table), table["pp_chances"].isna().sum())
    kept = {p.stem[len("team_totals_"):]: pd.read_parquet(p) for p in sorted(out.glob("team_totals_*.parquet"))}
    if kept:
        paths.write_parquet(advanced(kept), out / "team_advanced.parquet")
        log.info("%s -> %s", ", ".join(kept), out / "team_advanced.parquet")


if __name__ == "__main__":
    main()
