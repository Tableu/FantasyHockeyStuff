"""A browser with no league (2026-12-25): it sees the views that need none -- /status, Games and a
game -- through a public view with nobody owned and no fantasy points; every view that needs a
plan still asks it to add a league."""

import datetime as dt

import games

GAME = 2026020500
SCORE = {"currentDate": "2026-12-25", "games": [{
    "id": GAME, "gameState": "LIVE", "startTimeUTC": "2026-12-26T00:00:00Z",
    "awayTeam": {"abbrev": "EDM", "score": 1, "sog": 10}, "homeTeam": {"abbrev": "CGY", "score": 0, "sog": 8},
    "periodDescriptor": {"number": 2, "periodType": "REG"}, "clock": {"timeRemaining": "10:00"},
    "goals": [{"playerId": 97, "name": {"default": "C. McDavid"}, "strength": "pp", "teamAbbrev": "EDM",
               "timeInPeriod": "05:00", "periodDescriptor": {"number": 1, "periodType": "REG"},
               "awayScore": 1, "homeScore": 0, "assists": [{"playerId": 29, "name": {"default": "L. Draisaitl"}}]}],
}]}


class StubFeed:
    def __init__(self, body):
        self.body, self.final, self.version = body, False, 1

    def get(self):
        return self.body


def stub_feeds(monkeypatch):
    def feed(self, url, html=False):
        if "/score/" in url:
            return StubFeed(SCORE)
        return StubFeed({"games": []})
    monkeypatch.setattr(games.FeedStore, "feed", feed)
    monkeypatch.setattr(games.FeedStore, "score_now", lambda self: SCORE)


def test_status_without_a_league(server_app):
    _, call, _ = server_app
    got = call("GET", "/status")
    assert got.status_code == 200
    body = got.json()
    assert body["league"] is None and body["leagues"] == [] and body["features"] == {"fantasy": False}
    assert dt.date.fromisoformat(body["day"])


def test_status_with_a_league_says_fantasy(server_app, added_league, make_user):
    _, call, _ = server_app
    _, a = make_user(added_league.name)
    assert call("GET", "/status", a).json()["features"] == {"fantasy": True}


def test_views_that_need_a_plan_still_ask_for_a_league(server_app):
    _, call, _ = server_app
    for path in ("/roster", "/plan", "/players", "/matchup", "/choices", "/suggestions", "/week"):
        got = call("GET", path)
        assert got.status_code == 404 and got.json()["detail"]["add"] is True, path


def test_another_users_league_is_still_nothing(server_app, added_league):
    _, call, _ = server_app
    for path in ("/status", "/games", "/games/week"):
        got = call("GET", f"{path}?league={added_league.name}")
        assert got.status_code == 404 and "week" not in got.json() and "games" not in got.json()


def test_games_week_is_monday_to_sunday(server_app, monkeypatch):
    stub_feeds(monkeypatch)
    _, call, _ = server_app
    got = call("GET", "/games/week").json()
    days = [dt.date.fromisoformat(d["date"]) for d in got["week"]]
    assert got["league"] is None and len(days) == 7 and days[0].weekday() == 0
    assert days == [days[0] + dt.timedelta(days=i) for i in range(7)]


def test_games_and_goals_without_owners_or_points(server_app, monkeypatch):
    stub_feeds(monkeypatch)
    _, call, _ = server_app
    got = call("GET", "/games").json()
    assert got["fantasy"] is False and got["games"][0]["mine"] == 0 and got["games"][0]["opp"] == 0
    goals = call("GET", "/goals").json()
    assert goals["fantasy"] is False and goals["totals"] == {"me": 0.0, "opp": 0.0}
    goal = goals["goals"][0]
    assert goal["scorer"]["owner"] is None and goal["scorer"]["points"] is None
    assert all(a["points"] is None for a in goal["assists"])


def test_box_lines_have_no_fantasy_points():
    g = games.Games(lambda: None, None, None, store=None)
    box = {"homeTeam": {"abbrev": "CGY"}, "playerByGameStats": {"homeTeam": {
        "forwards": [{"playerId": 1, "name": {"default": "A"}, "goals": 1, "sog": 2}],
        "goalies": [{"playerId": 30, "name": {"default": "G"}, "decision": "W", "saves": 20}]}}}
    players = g._box_players(box, "homeTeam", g._special_points([]), g._owners())
    assert [p["fantasy"] for p in players] == [None, None]
    assert g._play_points({"typeDescKey": "goal", "details": {"scoringPlayerId": 1}}, g._owners(), {}) == {}
