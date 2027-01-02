"""ESPN's matchup periods come from the league's settings (espn-la 2026-27's real mSettings): a
two-week playoff period is one period, and the week holding a day is found while ESPN still
calls last week current."""
import datetime as dt
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from platforms.espn import Espn

SETTINGS = Path(__file__).resolve().parents[1] / "fixtures/settings/espn-1747127466/mSettings.json"
DAY_ONE = dt.date(2026, 9, 29)          # scoring period 1, a Tuesday


def adapter(latest=70, current=11, transaction=None):
    """An Espn reading the fixture's settings and a made-up status (no network)."""
    a = Espn(1747127466, 2027)
    settings = json.loads(SETTINGS.read_text(encoding="utf-8"))
    status = {"firstScoringPeriod": 1, "finalScoringPeriod": 194, "latestScoringPeriod": latest,
              "currentMatchupPeriod": current}
    if transaction:
        status["transactionScoringPeriod"] = transaction
    a._scores_at = time.monotonic()                 # as just read: never asked of ESPN
    a._cache.update({"day_one": DAY_ONE, "mSettings": settings if "settings" in settings else {"settings": settings},
                     "mStatus": {"status": status},
                     "mMatchupScore": {"status": {"currentMatchupPeriod": current}, "schedule": [
                         {"matchupPeriodId": 11, "home": {"teamId": 5, "totalPoints": 40.0},
                          "away": {"teamId": 2, "totalPoints": 30.0}},
                         {"matchupPeriodId": 12, "home": {"teamId": 5}, "away": {"teamId": 3}},
                         {"matchupPeriodId": 24, "home": {"teamId": 5}, "away": {"teamId": 7}},
                     ]}})
    return a


def test_regular_weeks_and_first_short_week():
    a = adapter()
    assert a.period_of(dt.date(2026, 9, 29)) == (1, dt.date(2026, 9, 29), dt.date(2026, 10, 4))
    assert a.period_of(dt.date(2026, 12, 7)) == (11, dt.date(2026, 12, 7), dt.date(2026, 12, 13))


def test_playoff_period_is_two_weeks():
    a = adapter()
    round_one = (24, dt.date(2027, 3, 8), dt.date(2027, 3, 21))
    assert a.period_of(dt.date(2027, 3, 8)) == a.period_of(dt.date(2027, 3, 15)) == round_one
    # The round's second Monday, planned Sunday night: still the round, still its opponent.
    assert a.matchup(5, dt.date(2027, 3, 15)).opponent_id == 7


def test_new_week_while_espn_says_last_week():
    a = adapter(latest=69, current=11)              # Sunday Dec 6's day, period 11 not yet begun
    assert a.matchup(5, dt.date(2026, 12, 14)).opponent_id == 3
    board = a.scoreboard(dt.date(2026, 12, 14))
    assert board.period == 12 and board.first_day == dt.date(2026, 12, 14)


def test_days_past_the_last_period():
    a = adapter(latest=190, transaction=191)        # Apr 7: the season's days run past the playoffs
    assert a.period_of(dt.date(2027, 4, 7)) is None
    assert a.move_period() == (25, dt.date(2027, 3, 22), dt.date(2027, 4, 4))


def test_a_server_up_since_last_week_knows_the_new_one():
    """mStatus is kept for good; the scores' own status is the newer word on the day."""
    a = adapter(latest=75, current=11)              # Sunday Dec 12 when the server read it
    a._cache["mMatchupScore"]["status"]["latestScoringPeriod"] = 77
    assert a.scoreboard().period == 12


def test_days_asked_together_share_the_scores(monkeypatch):
    a, asked = adapter(), []

    class Answer:
        status_code = 200

        def __init__(self, view):
            self.view = view

        def raise_for_status(self):
            pass

        def json(self):
            return scores if self.view == "mMatchupScore" else {"teams": [{"id": 5, "roster": {"entries": []}}]}

    def get(url, params, **_):
        asked.append(params["view"])
        time.sleep(0.02)
        return Answer(params["view"])
    scores = a._cache["mMatchupScore"]
    a._scores_at = float("-inf")
    monkeypatch.setattr("platforms.espn.requests.get", get)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda n: a.day_lineup(5, dt.date(2026, 12, 7) + dt.timedelta(days=n)), range(3)))
    assert sorted(asked) == ["mMatchupScore"] + ["mRoster"] * 3
