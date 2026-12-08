"""The platform calls last week current until it rolls over: the Matchup shows the week holding today."""
import datetime as dt
from types import SimpleNamespace

import matchup
from platforms.base import Scoreboard, WeekScore


def board(period, first, opponent, points):
    return Scoreboard(period=period, first_day=first, last_day=first + dt.timedelta(days=6),
                      teams=[WeekScore(team_id=1, name="Me", points=points, opponent_id=opponent),
                             WeekScore(team_id=opponent, name="Them", points=points / 2, opponent_id=1)])


class FakeAdapter:
    def __init__(self, current):
        self.current, self.asked = current, []

    def scoreboard(self, day=None):
        self.asked.append(day)
        if day is None:
            return self.current
        monday = day - dt.timedelta(days=day.weekday())
        return board(10, monday, opponent=3, points=0.0)

    def daily_points(self, team_id):
        first = self.current.first_day
        return {first + dt.timedelta(days=n): (10.0, 5.0) for n in range(7)}


def view(adapter, plan=None):
    m = matchup.Matchups(today=dt.date.today)
    m.adapters["x"] = adapter
    return m.view(SimpleNamespace(name="x", team_id=1), plan)


def test_stale_week_shows_the_new_one():
    today = dt.date.today()
    last_monday = today - dt.timedelta(days=today.weekday() + 7)
    adapter = FakeAdapter(board(9, last_monday, opponent=2, points=120.0))
    shown = view(adapter, {"week": 10, "p_win": 0.6, "matchup_projection": {"me": {"nights": {}}, "opp": {"nights": {}}}})
    assert shown["period"] == 10 and shown["today"] == today.isoformat()
    assert shown["opp"]["name"] == "Them" and shown["you"]["points"] == 0.0
    assert shown["p_win"] == 0.6                    # the plan's new week matches
    assert adapter.asked == [None, today]


def test_current_week_is_used():
    today = dt.date.today()
    monday = today - dt.timedelta(days=today.weekday())
    adapter = FakeAdapter(board(9, monday, opponent=2, points=50.0))
    shown = view(adapter)
    assert shown["period"] == 9 and adapter.asked == [None]


def test_lagging_day_shows_today_live():
    """The platform has scored up to yesterday only: yesterday is final, today live at nothing yet."""
    today = dt.date.today()
    monday = today - dt.timedelta(days=today.weekday())

    class Lagging(FakeAdapter):
        def daily_points(self, team_id):
            return {monday + dt.timedelta(days=n): (10.0, 5.0) for n in range(today.weekday())}

    shown = view(Lagging(board(9, monday, opponent=2, points=50.0)))
    states = {d["day"]: d["state"] for d in shown["days"]}
    assert shown["today"] == today.isoformat() and states[today.isoformat()] == "live"
    assert all(states[(monday + dt.timedelta(days=n)).isoformat()] == "final" for n in range(today.weekday()))
    assert all(s == "proj" for d, s in states.items() if d > today.isoformat())


def test_platform_day_turns_at_3am_pacific():
    utc = lambda text: dt.datetime.fromisoformat(text)          # naive UTC, as the server's clock
    assert matchup.platform_today(utc("2026-12-08T10:59:00")) == dt.date(2026, 12, 7)   # 2:59 AM PST
    assert matchup.platform_today(utc("2026-12-08T11:00:00")) == dt.date(2026, 12, 8)   # 3:00 AM PST
    assert matchup.platform_today(utc("2026-07-08T09:59:00")) == dt.date(2026, 7, 7)    # 2:59 AM PDT
