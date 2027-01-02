#!/usr/bin/env python
"""The player page's Advanced numbers (plan: ~/.claude/plans/player-page.md): every season's sums
(advanced_skaters_*.parquet / advanced_goalies_*.parquet, build_advanced_seasons.py) as the stats the
page shows, one row per player per season, under data/features/:

- `player_advanced_skaters.parquet`: `group` (F or D), `gp`, the 17 SKATER_STATS, and his expected
  goals, assists and PP points with the counts scored as they happened -- the server prices those at
  a league's own values for xFP/g.
- `player_advanced_goalies.parquet`: `gp`, `starts`, the 12 GOALIE_STATS and `xga_scale`, which the
  game log multiplies a game's xGA by.
- `player_last10_skaters.parquet`, `player_last10_goalies.parquet`: the same for the newest season
  over each skater's last 10 games and each goalie's last 10 starts (relief left out), with
  `first_date` and `last_date`; the percentiles are among everyone's last 10.

`{stat}_pct` is his percentile (0-100, the share at or below him) among the season's forwards,
defensemen or goalies with MIN_GAMES games (goalies: starts), NaN when he has fewer. It is of the
value itself: fewer high-danger shots against is a low percentile, and the page flips it.
Percentages are 0-100, PDO is on the 1000 scale.

A skater's luck stats in USUAL_STATS are held to his own past instead: `{stat}_usual` is what he
would normally have (his seasons before this one, pulled toward his position's average: USUAL_WEIGHTS),
and the percentile is of the value minus that, so a good finisher is not "running hot" every year.

Reads files only, no database. Needs season_totals.parquet (build_season_history.py) for the careers.

    python build_player_advanced.py
"""

import argparse
import logging

import numpy as np
import pandas as pd

import paths

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("player-advanced")

MIN_GAMES = 10
LAST_STARTS = 10                    # a goalie's last 10; a skater's are build_advanced_seasons.LAST_GAMES
MIN_CAREER_SHOTS = 200              # before his career SH% is one to compare with
MIN_CAREER_SHOTS_AGAINST = 1500     # the same for a goalie's SV%

SKATER_STATS = ["attempts_pg", "chances_pg", "high_danger_pg", "ixg_pg",
                "toi_5v5_pg", "pp_toi_pg", "pp_share", "oz_start_pct",
                "cf_pct", "xg_pct", "xgf_60",
                "goals_minus_ixg", "sh_pct", "sh_pct_vs_career", "on_ice_sh_pct", "ipp", "pdo"]
GOALIE_STATS = ["sv_pct", "gsax", "sv_pct_5v5", "quality_start_pct",
                "start_share", "shots_per_start", "xga_per_start", "high_danger_per_start",
                "goals_for_per_start", "win_pct",
                "sv_pct_vs_career", "high_danger_sv_pct"]

# What a unit of each expected stat was worth over 2024-25, by position: goals per ixG, assists per
# teammates' xG with him on the ice, PP points per on-ice PP xG. Tested on the three seasons: closer
# to a player's later FP/g than his FP/g so far (plan, History).
XFP_SCALES = {"F": (1.006, 0.511, 0.646), "D": (1.026, 0.318, 0.631)}
# How much of the average his past is mixed with, in units of the stat's denominator: (numerator,
# denominator, weight). Each predicts a player's next season better than the average alone or his own
# past alone; picked on 2024-25, held on 2025-26 and on 2026-27 to January 1. His on-ice save % did
# not repeat at all, so PDO's usual takes the average there.
USUAL_WEIGHTS = {"finishing": ("goals", "ixg", 60), "sh": ("goals", "shots", 150),
                 "on_ice_sh": ("gf_5v5", "sf_5v5", 1500), "ipp": ("points", "gf_all", 60)}
USUAL_STATS = ["goals_minus_ixg", "sh_pct", "on_ice_sh_pct", "ipp", "pdo"]
COUNTED = ["shp", "shots", "pim", "hits", "blocks"]     # xFP/g takes these as they happened


def percentiles(stats: pd.DataFrame, qualified: pd.Series, groups: pd.Series) -> pd.DataFrame:
    ranks = stats[qualified].groupby(groups[qualified]).rank(pct=True) * 100
    return ranks.reindex(stats.index).add_suffix("_pct")


def finite(stats: pd.DataFrame) -> pd.DataFrame:
    """A rate over nothing (no shots, no goals on the ice) is unknown, not infinite."""
    return stats.replace([np.inf, -np.inf], np.nan)


def usual_rate(now: pd.DataFrame, past: pd.DataFrame, top: str, bottom: str, weight: float) -> pd.Series:
    """Each player's usual `top` per `bottom`: his position's average in `now` (indexed by player)
    plus how far above his position's average of the day he was over `past`, shrunk by `weight`."""
    sides = lambda table: pd.Series(np.where(table["position"] == "D", "D", "F"), index=table.index)
    side = sides(now)
    average = now.groupby(side)[top].sum() / now.groupby(side)[bottom].sum()
    each = past.groupby([past["season"], sides(past)])[[top, bottom]].transform("sum")
    above = (past[top] - past[bottom] * each[top] / each[bottom]).groupby(past["player_id"]).sum()
    seen = past.groupby("player_id")[bottom].sum()
    return side.map(average) + (above / (seen + weight)).reindex(now.index).fillna(0)


def usual_stats(a: pd.DataFrame, past: pd.DataFrame, career: pd.DataFrame) -> pd.DataFrame:
    """USUAL_STATS as he would normally have them: `a` the sums by player, `past` the same of earlier
    seasons, `career` the goals and shots of every earlier season."""
    a, past = (t.assign(points=t["goals"] + t["assists"]) for t in (a, past))
    rate = {k: usual_rate(a, career if k == "sh" else past, *how) for k, how in USUAL_WEIGHTS.items()}
    side = a["position"] == "D"
    saved = 1 - a.groupby(side)["ga_5v5"].transform("sum") / a.groupby(side)["sa_5v5"].transform("sum")
    return pd.DataFrame({
        "goals_minus_ixg": a["ixg"] * (rate["finishing"] - 1),
        "sh_pct": 100 * rate["sh"],
        "on_ice_sh_pct": 100 * rate["on_ice_sh"],
        "ipp": 100 * rate["ipp"],
        "pdo": 1000 * (rate["on_ice_sh"] + saved),
    })[USUAL_STATS]


def skater_table(sums: pd.DataFrame, totals: pd.DataFrame, season: str, earlier: pd.DataFrame | None = None) -> pd.DataFrame:
    """`earlier`: the sums of every season, with `season`; those before this one are his past."""
    a = sums.set_index("player_id")
    group = pd.Series(np.where(a["position"] == "D", "D", "F"), index=a.index)
    career = totals[~totals["is_goalie"] & (totals["season"] < season)]
    past = career.groupby("player_id")[["goals", "shots"]].sum()
    past = past[past["shots"] >= MIN_CAREER_SHOTS]
    career_sh = (past["goals"] / past["shots"]).reindex(a.index)
    sh = a["goals"] / a["shots"]
    stats = finite(pd.DataFrame({
        "attempts_pg": a["attempts"] / a["gp"],
        "chances_pg": a["chances"] / a["gp"],
        "high_danger_pg": a["high_danger"] / a["gp"],
        "ixg_pg": a["ixg"] / a["gp"],
        "toi_5v5_pg": a["toi_5v5"] / a["gp"] / 60,                      # minutes
        "pp_toi_pg": a["pp_toi"] / a["gp"] / 60,
        "pp_share": 100 * a["pp_toi"] / a["team_pp_toi"],
        "oz_start_pct": 100 * a["oz_starts"] / (a["oz_starts"] + a["dz_starts"]),
        "cf_pct": 100 * a["cf_5v5"] / (a["cf_5v5"] + a["ca_5v5"]),
        "xg_pct": 100 * a["xgf_5v5"] / (a["xgf_5v5"] + a["xga_5v5"]),
        "xgf_60": 3600 * a["xgf_5v5"] / a["toi_5v5"],
        "goals_minus_ixg": a["goals"] - a["ixg"],
        "sh_pct": 100 * sh,
        "sh_pct_vs_career": 100 * (sh - career_sh),
        "on_ice_sh_pct": 100 * a["gf_5v5"] / a["sf_5v5"],
        "ipp": 100 * (a["goals"] + a["assists"]) / a["gf_all"],
        "pdo": 1000 * (a["gf_5v5"] / a["sf_5v5"] + 1 - a["ga_5v5"] / a["sa_5v5"]),
    })[SKATER_STATS])
    earlier = sums.assign(season=season) if earlier is None else earlier
    usual = usual_stats(a, earlier[earlier["season"] < season], career)
    ranked = stats.assign(**{s: stats[s] - usual[s] for s in USUAL_STATS})
    scale = pd.DataFrame(XFP_SCALES, index=["goals", "assists", "ppp"]).T.loc[group].set_index(a.index)
    expected = pd.DataFrame({
        "x_goals": scale["goals"] * a["ixg"],
        "x_assists": scale["assists"] * (a["xgf_all"] - a["ixg"]),
        "x_ppp": scale["ppp"] * a["xgf_pp"]})
    table = pd.concat([a[["gp"]], stats, percentiles(ranked, a["gp"] >= MIN_GAMES, group), usual.add_suffix("_usual"),
                       expected, a[COUNTED]], axis=1)
    table.insert(0, "group", group)
    table.insert(0, "season", season)
    return table.reset_index()


def goalie_table(games: pd.DataFrame, totals: pd.DataFrame, season: str, recent: bool = False) -> pd.DataFrame:
    """`recent`: over each goalie's last LAST_STARTS starts. What they are held to -- the league's SV%,
    the xGA scale -- stays the season's."""
    g = games.copy()
    shots, goals = g["shots_against"].sum(), g["goals_against"].sum()
    league_sv = 1 - goals / shots
    scale = goals / g["xga"].sum()
    g["xga"] *= scale                                   # the season's xGA adds up to its goals
    g["quality"] = g["saves"] / g["shots_against"].clip(lower=1) >= league_sv
    g["won"] = g["decision"] == "W"
    team_games = g.groupby("team_id")["game_id"].nunique()
    if recent:
        everyone_played = g.sort_values(["game_date", "game_id"])
        g = everyone_played[everyone_played["is_starter"].astype(bool)].groupby("player_id").tail(LAST_STARTS)
    started = g[g["is_starter"].astype(bool)]
    counts = ["shots_against", "saves", "goals_against", "xga", "high_danger_shots", "high_danger_goals",
              "shots_5v5", "goals_5v5", "team_score", "quality", "won"]
    a = g.groupby("player_id")[counts].sum().astype(float)
    b = started.groupby("player_id")[counts].sum().astype(float).reindex(a.index)
    starts = started.groupby("player_id").size().reindex(a.index, fill_value=0)
    # A traded goalie's share is of an average of his teams' games.
    his_teams = g.drop_duplicates(["player_id", "team_id"])
    available = his_teams["team_id"].map(team_games).groupby(his_teams["player_id"]).mean()
    start_share = 100 * starts / available
    if recent:                                          # of his team's own last games: the share he started
        start_share = recent_start_share(everyone_played).reindex(a.index)

    # His career against each season's own league SV%: the league's has fallen .024 since 2014-15.
    past = totals[totals["is_goalie"] & (totals["season"] < season)]
    league = past.groupby("season")[["saves", "shots_against"]].sum()
    above = past["saves"] - past["shots_against"] * past["season"].map(league["saves"] / league["shots_against"])
    career = pd.DataFrame({"above": above, "shots": past["shots_against"]}).groupby(past["player_id"]).sum()
    career = career[career["shots"] >= MIN_CAREER_SHOTS_AGAINST]
    sv = a["saves"] / a["shots_against"]
    stats = finite(pd.DataFrame({
        "sv_pct": 100 * sv,
        "gsax": a["xga"] - a["goals_against"],
        "sv_pct_5v5": 100 * (1 - a["goals_5v5"] / a["shots_5v5"]),
        "quality_start_pct": 100 * b["quality"] / starts,
        "start_share": start_share,
        "shots_per_start": b["shots_against"] / starts,
        "xga_per_start": b["xga"] / starts,
        "high_danger_per_start": b["high_danger_shots"] / starts,
        "goals_for_per_start": b["team_score"] / starts,
        "win_pct": 100 * b["won"] / starts,
        "sv_pct_vs_career": 100 * (sv - league_sv - (career["above"] / career["shots"]).reindex(a.index)),
        "high_danger_sv_pct": 100 * (1 - a["high_danger_goals"] / a["high_danger_shots"]),
    })[GOALIE_STATS])
    everyone = pd.Series("G", index=a.index)
    table = pd.concat([stats, percentiles(stats, starts >= MIN_GAMES, everyone)], axis=1)
    table.insert(0, "starts", starts)
    table.insert(0, "gp", g.groupby("player_id").size())
    table.insert(0, "season", season)
    table["xga_scale"] = scale
    if recent:
        table[["first_date", "last_date"]] = g.groupby("player_id")["game_date"].agg(["min", "max"])
    return table.reset_index()


def recent_start_share(games: pd.DataFrame) -> pd.Series:
    """The share of his team's last LAST_STARTS games each goalie started (`games` in date order; his
    team is the one he started for last)."""
    order = games.drop_duplicates(["team_id", "game_id"]).groupby("team_id").tail(LAST_STARTS)
    started = games[games["is_starter"].astype(bool)]
    in_window = started.merge(order[["team_id", "game_id"]], on=["team_id", "game_id"])
    counts = in_window.groupby(["player_id", "team_id"]).size()
    his_team = started.groupby("player_id")["team_id"].last()
    share = [100 * counts.get((player, team), 0) / (order["team_id"] == team).sum() for player, team in his_team.items()]
    return pd.Series(share, index=his_team.index, dtype=float)


def season_sums(kind: str) -> dict:
    """{season: its sums}, oldest first."""
    prefix = f"advanced_{kind}_"
    files = sorted(paths.FEATURES_DIR.glob(f"{prefix}*.parquet"))
    if not files:
        raise SystemExit(f"no {prefix}*.parquet -- run build_advanced_seasons.py first")
    return {f.stem.removeprefix(prefix): pd.read_parquet(f) for f in files}


def build(kind: str, make, sums: dict, totals: pd.DataFrame, *more) -> pd.DataFrame:
    table = pd.concat([make(s, totals, season, *more) for season, s in sums.items()], ignore_index=True)
    paths.write_parquet(table, paths.FEATURES_DIR / f"player_advanced_{kind}.parquet")
    return table


def main():
    argparse.ArgumentParser(description=__doc__.splitlines()[0]).parse_args()
    totals = pd.read_parquet(paths.FEATURES_DIR / "season_totals.parquet")
    totals["is_goalie"] = totals["is_goalie"].astype(bool)
    by_season = season_sums("skaters")
    earlier = pd.concat([s.assign(season=season) for season, s in by_season.items()], ignore_index=True)
    skaters = build("skaters", skater_table, by_season, totals, earlier)
    goalies = build("goalies", goalie_table, season_sums("goalies"), totals)
    season = skaters["season"].max()
    recent = paths.FEATURES_DIR / f"recent_skaters_{season}.parquet"
    if recent.exists():
        sums = pd.read_parquet(recent)
        table = skater_table(sums, totals, season, earlier).merge(sums[["player_id", "first_date", "last_date"]], on="player_id")
        paths.write_parquet(table, paths.FEATURES_DIR / "player_last10_skaters.parquet")
    games = pd.read_parquet(paths.FEATURES_DIR / f"advanced_goalies_{season}.parquet")
    paths.write_parquet(goalie_table(games, totals, season, recent=True), paths.FEATURES_DIR / "player_last10_goalies.parquet")
    log.info("%d skater and %d goalie seasons, %s to %s -> %s", len(skaters), len(goalies),
             skaters["season"].min(), skaters["season"].max(), paths.FEATURES_DIR)


if __name__ == "__main__":
    main()
