"""The Matchup shows the last scores at once while new ones are read behind them (matchup.Kept), and
a week's days are read together (platforms/fleaflicker.py daily_points)."""
import datetime as dt
import threading
import time
from types import SimpleNamespace

import pytest

import matchup
from platforms.fleaflicker import Fleaflicker


def wait(until, seconds=5):
    end = time.time() + seconds
    while not until() and time.time() < end:
        time.sleep(0.005)
    assert until()


def test_old_scores_show_while_new_ones_are_read():
    kept, go, reads = matchup.Kept(), threading.Event(), []

    def slow():
        reads.append(1)
        assert go.wait(5)
        return "new"
    assert kept.get(lambda: "old", 60) == ("old", False)
    assert kept.get(slow, 60) == ("old", False) and not reads           # still fresh
    assert [kept.get(slow, 0) for _ in range(3)] == [("old", True)] * 3
    go.set()
    wait(lambda: not kept.behind)
    assert reads == [1] and kept.get(slow, 60) == ("new", False)        # the three shared one read


def test_a_failed_read_is_the_next_caller_s_error():
    """Old scores are not shown for ever once the platform stops answering."""
    kept = matchup.Kept()

    def down():
        raise SystemExit("not authorized")
    kept.get(lambda: "old", 60)
    assert kept.get(down, 0) == ("old", True)
    wait(lambda: not kept.behind)
    with pytest.raises(SystemExit):
        kept.get(down, 60)
    assert kept.get(lambda: "back", 60) == ("back", False)


def test_first_callers_together_share_a_read():
    kept, reads, got = matchup.Kept(), [], []

    def read():
        reads.append(1)
        time.sleep(0.05)
        return "scores"
    threads = [threading.Thread(target=lambda: got.append(kept.get(read, 60))) for _ in range(4)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert reads == [1] and got == [("scores", False)] * 4


def test_yesterday_s_scores_are_not_today_s():
    day = [dt.date(2027, 1, 2)]
    m, league = matchup.Matchups(today=lambda: day[0]), SimpleNamespace(name="x")
    first = m._kept(league, "scores", day[0])
    assert m._kept(league, "scores", day[0]) is first
    day[0] += dt.timedelta(days=1)
    assert m._kept(league, "scores", day[0]) is not first and len(m.kept) == 1


def test_fleaflicker_days_are_read_once_each(monkeypatch):
    noon = lambda n: str(int(dt.datetime(2026, 12, 28 + n, 20, tzinfo=dt.timezone.utc).timestamp() * 1000))
    periods = [{"ordinal": n, "startEpochMilli": noon(n)} for n in range(4)]
    asked = []

    def get(endpoint, **params):
        asked.append((endpoint, params.get("scoring_period")))
        if endpoint == "FetchLeagueScoreboard":
            return {"games": [{"id": 9, "home": {"id": 1}, "away": {"id": 2}}]}
        day = params.get("scoring_period", 2)
        points = lambda x: {"scoringPeriod": {"value": {"value": x}}}
        return {"scoringPeriod": periods[2], "eligiblePeriods": periods, "pointsHome": points(day + 1.0), "pointsAway": points(0.5)}
    adapter = Fleaflicker(12090)
    monkeypatch.setattr(adapter, "_get", get)
    points = adapter.daily_points(1)
    assert list(points.values()) == [(1.0, 0.5), (2.0, 0.5), (3.0, 0.5)]        # in order, tomorrow left out
    adapter.day_lineup(1, next(iter(points)))
    assert len(asked) == len(set(asked)) == 4                                   # the lineups ask nothing more
