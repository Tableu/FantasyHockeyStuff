"""score/now lags a day until the NHL rolls it over: today's scoreboard comes from score/{today}."""
import datetime as dt

import games


class FakeFeed:
    def __init__(self, body):
        self.body, self.as_of = body, dt.datetime.now(dt.timezone.utc)

    def get(self):
        return self.body


def store_with(tmp_path, monkeypatch, bodies):
    store = games.FeedStore(tmp_path)
    asked = []

    def feed(url, html=False):
        asked.append(url.rsplit("/", 1)[-1])
        return FakeFeed(bodies[url.rsplit("/", 1)[-1]])

    monkeypatch.setattr(store, "feed", feed)
    return store, asked


def test_lagging_score_now_reads_today(tmp_path, monkeypatch):
    today = dt.date.today()
    yesterday = (today - dt.timedelta(days=1)).isoformat()
    store, asked = store_with(tmp_path, monkeypatch, {
        "now": {"currentDate": yesterday, "games": [{"id": 1, "gameState": "FINAL"}]},
        today.isoformat(): {"currentDate": today.isoformat(), "games": [{"id": 2}]},
    })
    data = store.score_now()
    assert data["currentDate"] == today.isoformat()
    assert [g["id"] for g in data["games"]] == [2]
    assert asked == ["now", today.isoformat()]


def test_current_score_now_is_used(tmp_path, monkeypatch):
    today = dt.date.today().isoformat()
    store, asked = store_with(tmp_path, monkeypatch, {"now": {"currentDate": today, "games": [{"id": 3}]}})
    assert [g["id"] for g in store.score_now()["games"]] == [3]
    assert asked == ["now"]


def test_game_on_past_midnight_keeps_yesterday(tmp_path, monkeypatch):
    today = dt.date.today()
    yesterday = (today - dt.timedelta(days=1)).isoformat()
    store, asked = store_with(tmp_path, monkeypatch, {
        "now": {"currentDate": yesterday, "games": [{"id": 1, "gameState": "FINAL"},
                                                    {"id": 4, "gameState": "LIVE"}]},
    })
    assert [g["id"] for g in store.score_now()["games"]] == [1, 4]
    assert asked == ["now"]


def test_postponed_game_does_not_pin_yesterday(tmp_path, monkeypatch):
    today = dt.date.today()
    yesterday = (today - dt.timedelta(days=1)).isoformat()
    store, asked = store_with(tmp_path, monkeypatch, {
        "now": {"currentDate": yesterday, "games": [{"id": 1, "gameState": "FUT"}]},
        today.isoformat(): {"currentDate": today.isoformat(), "games": [{"id": 2}]},
    })
    assert [g["id"] for g in store.score_now()["games"]] == [2]
