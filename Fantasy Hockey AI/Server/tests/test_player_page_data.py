"""The player page's stored data (plan player-page, step 1), offline: what is kept of a player's NHL
page (pipeline field_map.career_rows) and the season sums of the advanced stats
(ModelFeatures/build_advanced_seasons.py)."""

import importlib.util
import sys
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[3]
FEATURES = ROOT / "Fantasy Hockey AI" / "ModelFeatures"
sys.path.insert(0, str(ROOT / "pipeline"))

from nhl_pipeline.api import field_map  # noqa: E402


@pytest.fixture
def advanced(monkeypatch):
    """build_advanced_seasons, whose `paths` and `features` are ModelFeatures' own: the server's
    modules of those names are put back afterwards."""
    names = ("paths", "nhlstats_db", "features", "features.extract")
    for name in names:
        monkeypatch.delitem(sys.modules, name, raising=False)
    monkeypatch.syspath_prepend(str(FEATURES))
    spec = importlib.util.spec_from_file_location("build_advanced_seasons", FEATURES / "build_advanced_seasons.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    yield module
    for name in names:
        sys.modules.pop(name, None)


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
