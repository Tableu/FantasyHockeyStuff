"""The stat fixes of plan stat-verification (2026-12-13), offline: NST's scoring-chance values and
rebound/rush rules (ShotModel/shot_features.py), ice time by situation from shifts
(pipeline calc/situation_toi.py) and the order removed plays are pruned in (ingest/plays.py)."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT / "pipeline"))

_spec = importlib.util.spec_from_file_location("shot_features", ROOT / "Fantasy Hockey AI" / "ShotModel" / "shot_features.py")
shot_features = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(shot_features)

from nhl_pipeline.calc import situation_toi  # noqa: E402
from nhl_pipeline.ingest import plays as ingest_plays  # noqa: E402


def test_danger_zones_and_adjustments():
    x = [80, 60, 60, 75, 40, 20, 80]
    y = [0, 5, 15, 14, 0, 0, 0]
    reb = [0, 0, 0, 0, 1, 1, 0]
    rush = [0, 0, 0, 0, 0, 0, 0]
    blk = [0, 0, 0, 0, 0, 0, 1]
    v = shot_features.danger(x, y, reb, rush, blk)
    # slot 3; centre strip 2; band 2; wedge 2 (22 - 0.65*6 = 18.1 >= 14); rest-of-zone 1 + rebound;
    # neutral zone never a chance; slot blocked 3 - 1
    assert list(v) == [3, 2, 2, 2, 2, 0, 2]


def _game(events):
    """events: (event_type, t, team, raw_x) in feed order, one period of game 1, home team 1
    attacking right (raw x = normalised x)."""
    plays = pd.DataFrame([{"PlayID": i + 1, "GameID": 1, "PeriodNumber": 1, "PeriodTimeSeconds": t,
                           "EventType": e, "TeamID": team, "XCoordinate": x, "YCoordinate": 0}
                          for i, (e, t, team, x) in enumerate(events)])
    shot_rows = plays[plays.EventType.isin(shot_features.SHOT_EVENTS)]
    shots = pd.DataFrame({"ShotID": shot_rows.PlayID + 100, "PlayID": shot_rows.PlayID, "XCoordinate": shot_rows.XCoordinate,
                          "YCoordinate": 0})
    return shots, plays


def test_rebound_any_team_and_stoppage_resets():
    shots, plays = _game([
        ("faceoff", 0, 1, 0), ("missed-shot", 10, 1, 70), ("shot-on-goal", 12, 2, 70),
        ("stoppage", 13, None, None), ("faceoff", 13, 1, 69), ("shot-on-goal", 15, 1, 70),
    ])
    f = shot_features.chance_events(shots, plays).set_index("ShotID")
    assert f.loc[103, "rebound"] == 1           # within 3 s of another team's miss
    assert f.loc[102, "rebound"] == 0
    assert f.loc[106, "rebound"] == 0           # the attempt before is across a stoppage


def test_rush_from_the_neutral_zone():
    shots, plays = _game([
        ("faceoff", 0, 1, 0), ("takeaway", 30, 1, 10), ("shot-on-goal", 33, 1, 60),
        ("hit", 50, 1, 70), ("shot-on-goal", 52, 1, 70),
    ])
    f = shot_features.chance_events(shots, plays).set_index("ShotID")
    assert f.loc[103, "rush"] == 1              # 3 s after an event at x = 10
    assert f.loc[105, "rush"] == 0              # the event before was in the offensive zone


class FakeCursor:
    def __init__(self, results):
        self.results, self.sql = list(results), []

    def execute(self, sql, *params):
        self.sql.append(" ".join(sql.split()))
        self._last = self.results.pop(0) if self.results else []
        return self

    def fetchone(self):
        return self._last[0]

    def fetchall(self):
        return self._last


def test_situation_toi_counts_skaters_per_second():
    home, away = 1, 2
    rows = []
    # 10 s of 5v5, then 10 s where the away team has 4 skaters (home 5v4)
    for i in range(5):
        rows.append(SimpleNamespace(PlayerID=10 + i, TeamID=home, PeriodNumber=1, ShiftStartSeconds=0, ShiftEndSeconds=20, IsGoalie=0))
    for i in range(4):
        rows.append(SimpleNamespace(PlayerID=20 + i, TeamID=away, PeriodNumber=1, ShiftStartSeconds=0, ShiftEndSeconds=20, IsGoalie=0))
    rows.append(SimpleNamespace(PlayerID=24, TeamID=away, PeriodNumber=1, ShiftStartSeconds=0, ShiftEndSeconds=10, IsGoalie=0))
    for team, pid in ((home, 1), (away, 2)):
        rows.append(SimpleNamespace(PlayerID=pid, TeamID=team, PeriodNumber=1, ShiftStartSeconds=0, ShiftEndSeconds=20, IsGoalie=1))
    by_strength = {(5, 5): 2, (5, 4): 3, (4, 5): 4}
    out = situation_toi.compute(FakeCursor([[(home,)], rows]), 1, by_strength)
    assert out[(10, home, 2)] == 10 and out[(10, home, 3)] == 10
    assert out[(20, away, 2)] == 10 and out[(20, away, 4)] == 10
    assert out[(24, away, 2)] == 10 and (24, away, 4) not in out


def test_prune_removed_deletes_children_first():
    cur = FakeCursor([[SimpleNamespace(PlayID=7, NHLPlayID=70), SimpleNamespace(PlayID=8, NHLPlayID=80)]])
    assert ingest_plays.prune_removed(cur, 1, {70}) == 1
    order = [s.split(" WHERE")[0] for s in cur.sql[1:]]
    assert order == ["DELETE FROM Analytics.ShotExpectedGoals", "DELETE FROM Game.Goals", "DELETE FROM Game.PlayOnIcePlayers",
                     "DELETE FROM Game.Shots", "DELETE FROM Game.Plays"]
    assert "(8)" in cur.sql[-1]
    assert ingest_plays.prune_removed(FakeCursor([]), 1, set()) == 0   # an empty feed deletes nothing
