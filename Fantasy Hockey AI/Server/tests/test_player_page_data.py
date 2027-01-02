"""The player page's stored data (plan player-page, steps 1-2), offline: what is kept of a player's NHL
page (pipeline field_map.career_rows), the season sums of the advanced stats
(ModelFeatures/build_advanced_seasons.py), the stats and percentiles made of them
(build_player_advanced.py) and their place in the nightly job."""

import datetime as dt
import importlib.util
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
FEATURES = ROOT / "Fantasy Hockey AI" / "ModelFeatures"
sys.path.insert(0, str(ROOT / "pipeline"))

from nhl_pipeline.api import field_map  # noqa: E402


@pytest.fixture
def load(monkeypatch):
    """Imports a ModelFeatures script, whose `paths` and `features` are that folder's own: the
    server's modules of those names are put back afterwards."""
    names = ("paths", "nhlstats_db", "features", "features.extract")
    for name in names:
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(str(FEATURES))

    def script(name):
        spec = importlib.util.spec_from_file_location(name, FEATURES / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    yield script
    for name in names:
        sys.modules.pop(name, None)


@pytest.fixture
def advanced(load):
    return load("build_advanced_seasons")


@pytest.fixture
def ranked(load):
    return load("build_player_advanced")


def test_career_rows_keep_plus_minus_and_faceoffs():
    nhl = {"season": 20192020, "sequence": 2, "leagueAbbrev": "NHL", "gameTypeId": 2, "gamesPlayed": 35,
           "plusMinus": -3, "faceoffWinningPctg": 0.3043, "avgToi": "18:00", "teamName": {"default": "Arizona Coyotes"}}
    junior = {"season": 20092010, "leagueAbbrev": "OHL", "gameTypeId": 2, "gamesPlayed": 57}
    kept = field_map.career_rows([nhl, junior])
    assert (kept[0]["plusMinus"], kept[0]["faceoffWinningPctg"]) == (-3, 0.3043)
    assert "avgToi" not in kept[0] and kept[0]["teamName"] == "Arizona Coyotes"
    assert "plusMinus" not in kept[1]                       # a league without it: absent, never 0


def test_skater_season_sums_across_teams(advanced):
    games = pd.DataFrame({"game_id": [3, 1, 2], "player_id": [7, 7, 8], "team_id": [20, 10, 10],
                          "position": ["C", "L", "D"], "goals": [1.0, 2.0, 0.0], "ixg": [0.5, 0.25, 0.1]})
    table = advanced.skater_season(games).set_index("player_id")
    assert list(table.loc[7, ["gp", "goals", "ixg"]]) == [2, 3.0, 0.75]
    assert table.loc[7, "position"] == "C"                  # his latest game's
    assert table.loc[8, "gp"] == 1


def test_zone_starts(advanced, monkeypatch):
    """Team 10 shoots at the right net, team 20 at the left; a faceoff at +69 is an offensive start
    for 10 and a defensive one for 20. Two faceoffs in one second: the later stands. A shift that
    begins between faceoffs is no start."""
    faceoffs = pd.DataFrame({"game_id": 1, "period": 1, "t": [0, 60, 60], "x": [0, 20, 69]})
    shots = pd.DataFrame({"game_id": 1, "team_id": [10, 10, 20], "period": 1, "shot_x": [70, 60, -75]})
    shifts = pd.DataFrame({"game_id": 1, "player_id": [7, 7, 8, 9], "team_id": [10, 10, 20, 10],
                           "period": 1, "t": [0, 60, 60, 61]})
    monkeypatch.setattr(advanced, "fetch", lambda cursor, sql, season: (
        faceoffs if "'faceoff'" in sql else shifts if "Game.Shifts" in sql else shots).copy())
    starts = advanced.zone_starts(None, 2).set_index("player_id")
    assert list(starts.loc[7, ["oz_starts", "dz_starts"]]) == [1, 0]      # the centre faceoff is neither
    assert list(starts.loc[8, ["oz_starts", "dz_starts"]]) == [0, 1]
    assert 9 not in starts.index


TOTALS = pd.DataFrame({
    "player_id": [1, 1, 2, 50, 50], "season": ["2024-25", "2025-26", "2025-26", "2025-26", "2026-27"],
    "position": ["C", "C", "L", "G", "G"], "is_goalie": [False, False, False, True, True], "goals": [20, 10, 1, 0, 0], "shots": [200, 100, 50, 0, 0],
    "saves": [0, 0, 0, 1840, 0], "shots_against": [0, 0, 0, 2000, 0]})


def skater_sums(**columns):
    base = {"player_id": [1, 2, 3, 4], "position": ["C", "L", "D", "R"], "gp": [10, 20, 10, 9]}
    counts = ["goals", "assists", "ppp", "shp", "shots", "hits", "blocks", "pim", "toi", "pp_toi", "attempts",
              "chances", "high_danger", "ixg", "toi_5v5", "cf_5v5", "ca_5v5", "gf_5v5", "ga_5v5", "sf_5v5",
              "sa_5v5", "xgf_5v5", "xga_5v5", "gf_all", "xgf_all", "xgf_pp", "oz_starts", "dz_starts", "team_pp_toi"]
    return pd.DataFrame({**base, **{c: [10.0] * 4 for c in counts}, **columns})


def test_skater_percentiles_are_within_position_and_need_ten_games(ranked):
    sums = skater_sums(attempts=[50.0, 40.0, 90.0, 90.0], shots=[40.0, 0.0, 10.0, 10.0], goals=[8.0, 0.0, 1.0, 1.0])
    table = ranked.skater_table(sums, TOTALS, "2026-27").set_index("player_id")
    assert list(table["group"]) == ["F", "F", "D", "F"]
    assert list(table["attempts_pg_pct"][:3]) == [100, 50, 100]          # 5 a game over 2; the D is alone
    assert table.loc[4, "attempts_pg"] == 10 and np.isnan(table.loc[4, "attempts_pg_pct"])   # 9 games
    assert table.loc[1, "sh_pct_vs_career"] == pytest.approx(10)         # 20% now, 30 of 300 before
    assert np.isnan(table.loc[2, "sh_pct"]) and np.isnan(table.loc[2, "sh_pct_vs_career"])   # no shots


def test_luck_is_against_his_own_past(ranked):
    """Two forwards shoot the same this season; 1 always scored twice his expected goals, 2 half."""
    past = skater_sums(ixg=[30.0] * 4, goals=[60.0, 15.0, 30.0, 30.0]).assign(season="2025-26")
    now = skater_sums(goals=[15.0, 15.0, 10.0, 15.0], gp=[10] * 4)
    table = ranked.skater_table(now, TOTALS, "2026-27", pd.concat([past, now.assign(season="2026-27")])).set_index("player_id")
    assert table.loc[1, "goals_minus_ixg"] == table.loc[2, "goals_minus_ixg"] == 5
    # The forwards score 1.5 a goal expected now, 105 on 90 before; 1 was 25 over that on 30, the weight 60.
    assert table.loc[1, "goals_minus_ixg_usual"] == pytest.approx(10 * (0.5 + 25 / 90))
    assert table.loc[1, "goals_minus_ixg_pct"] < table.loc[2, "goals_minus_ixg_pct"]      # only 2 runs hot
    alone = ranked.skater_table(now, TOTALS, "2026-27").set_index("player_id")            # no past: the average
    assert alone.loc[1, "goals_minus_ixg_usual"] == alone.loc[2, "goals_minus_ixg_usual"] == pytest.approx(5)


def test_expected_points_by_position(ranked):
    sums = skater_sums(ixg=[2.0] * 4, xgf_all=[12.0] * 4, xgf_pp=[3.0] * 4)
    table = ranked.skater_table(sums, TOTALS, "2026-27").set_index("player_id")
    assert list(table.loc[1, ["x_goals", "x_assists", "x_ppp"]]) == pytest.approx([2.012, 5.11, 1.938])
    assert list(table.loc[3, ["x_goals", "x_assists", "x_ppp"]]) == pytest.approx([2.052, 3.18, 1.893])


def test_goalie_table(ranked):
    """Team 5 plays ten games: goalie 50 starts nine and relieves in the tenth, which 51 starts."""
    row = {"team_id": 5, "decision": "W", "shots_against": 30, "saves": 28, "goals_against": 2, "team_score": 3,
           "xga": 1.0, "high_danger_shots": 5, "high_danger_goals": 1, "shots_5v5": 25, "goals_5v5": 1}
    games = pd.DataFrame([{**row, "game_id": i, "player_id": 50, "is_starter": 1} for i in range(9)]
                         + [{**row, "game_id": 9, "player_id": 50, "is_starter": 0, "decision": None},
                            {**row, "game_id": 9, "player_id": 51, "is_starter": 1, "decision": "L"}])
    table = ranked.goalie_table(games, TOTALS, "2026-27").set_index("player_id")
    assert list(table["gp"]) == [10, 1] and list(table["starts"]) == [9, 1]
    assert table.loc[50, "start_share"] == pytest.approx(90)
    assert table.loc[50, "win_pct"] == 100 and table.loc[51, "win_pct"] == 0
    assert table["xga_scale"].iloc[0] == pytest.approx(2)               # 22 goals on 11 xGA
    assert table.loc[50, "gsax"] == pytest.approx(0)
    assert np.isnan(table.loc[50, "sv_pct_pct"])                        # nine starts: no percentile
    assert table.loc[50, "sv_pct_vs_career"] == pytest.approx(0)        # league average then and now
    assert np.isnan(table.loc[51, "sv_pct_vs_career"])                  # no career


def test_last_ten_games_are_by_date(advanced):
    """Twelve games; the lowest id was postponed and played last, so it counts and the first two do not."""
    days = pd.date_range("2026-10-01", periods=12).date
    games = pd.DataFrame({"game_id": [*range(2, 13), 1], "game_date": days, "player_id": 7, "team_id": 10, "position": "C",
                          "goals": [1.0] * 2 + [0.0] * 9 + [5.0]})
    (row,) = advanced.recent_skaters(games).to_dict("records")
    assert (row["gp"], row["goals"], row["first_date"], row["last_date"]) == (10, 5.0, days[2], days[11])


def test_goalie_last_ten_starts(ranked):
    """Team 5 plays 14: goalie 50 starts the first twelve and relieves in the 13th; 51 starts the last two."""
    row = {"team_id": 5, "decision": "W", "shots_against": 30, "saves": 28, "goals_against": 2, "team_score": 3,
           "xga": 1.0, "high_danger_shots": 5, "high_danger_goals": 1, "shots_5v5": 25, "goals_5v5": 1}
    days = pd.date_range("2026-10-01", periods=14).date
    games = pd.DataFrame([{**row, "game_id": i, "game_date": days[i], "player_id": 50, "is_starter": 1,
                           "saves": 20 if i < 2 else 28, "goals_against": 10 if i < 2 else 2} for i in range(12)]
                         + [{**row, "game_id": 12, "game_date": days[12], "player_id": 50, "is_starter": 0}]
                         + [{**row, "game_id": i, "game_date": days[i], "player_id": 51, "is_starter": 1} for i in (12, 13)])
    season = ranked.goalie_table(games, TOTALS, "2026-27").set_index("player_id")
    table = ranked.goalie_table(games, TOTALS, "2026-27", recent=True).set_index("player_id")
    assert list(table["gp"]) == list(table["starts"]) == [10, 2]
    assert table.loc[50, "sv_pct"] == pytest.approx(100 * 28 / 30)      # the two bad starts and the relief are out
    assert table.loc[50, "start_share"] == 80 and table.loc[51, "start_share"] == 20      # of games 5-14
    assert (table["xga_scale"] == season["xga_scale"]).all()            # the season's own
    assert (table.loc[50, "first_date"], table.loc[50, "last_date"]) == (days[2], days[11])
    assert table.loc[50, "sv_pct_pct"] == 100 and np.isnan(table.loc[51, "sv_pct_pct"])


def test_nightly_builds_them_before_the_copy_back():
    import scheduled
    names = [command[0] for _, command in scheduled.steps("nightly", dt.date(2026, 12, 26), "db,1433")]
    assert names.index("build_season_history.py") < names.index("build_advanced_seasons.py")
    assert names[-5:] == ["build_advanced_seasons.py", "build_player_advanced.py", "build_power_play_chances.py",
                          "build_team_totals.py", "sync_back.py"]
