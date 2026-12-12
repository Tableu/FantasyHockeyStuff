"""GoalClock: a goal the NHL corrects (clock time, scorer) keeps the time it arrived, so the goal
feed's order holds (Raymond vs NYR, 2026-12-11, re-timed 23 minutes later and sorted above a
later goal)."""
import datetime as dt

import games

T0 = dt.datetime(2026, 12, 12, 1, 0, tzinfo=dt.timezone.utc)


def copy(*goals):
    return {"currentDate": "2026-12-11", "games": [{
        "id": 7, "startTimeUTC": "2026-12-12T00:00:00Z",
        "goals": [{"periodDescriptor": {"number": p}, "timeInPeriod": t, "playerId": pid}
                  for p, t, pid in goals]}]}


def at(minutes):
    return T0 + dt.timedelta(minutes=minutes)


def times(clock, *goals):
    game = copy()["games"][0]
    return [clock.time_of(game, {"periodDescriptor": {"number": p}, "timeInPeriod": t, "playerId": pid})
            for p, t, pid in goals]


def test_corrected_goal_keeps_its_arrival_time(tmp_path):
    clock = games.GoalClock(tmp_path)
    clock.observe(copy(), at(0))                                        # first look: no goals yet
    clock.observe(copy((2, "08:45", 1)), at(21))                        # Raymond's goal arrives
    clock.observe(copy((2, "08:45", 1), (2, "13:35", 2)), at(32))       # a later goal
    clock.observe(copy((2, "08:46", 3), (2, "13:35", 2)), at(38))       # scorer and clock fixed
    clock.observe(copy((2, "08:48", 3), (2, "13:35", 2)), at(44))       # clock fixed again
    assert times(clock, (2, "08:48", 3), (2, "13:35", 2)) == [(at(21), True), (at(32), True)]


def test_new_goal_away_from_a_vanished_one_is_its_own(tmp_path):
    clock = games.GoalClock(tmp_path)
    clock.observe(copy(), at(0))
    clock.observe(copy((1, "05:00", 1)), at(10))                        # later overturned
    clock.observe(copy((1, "09:00", 2)), at(20))                        # 4 minutes on: a new goal
    assert times(clock, (1, "09:00", 2)) == [(at(20), True)]


def test_correction_survives_a_restart(tmp_path):
    clock = games.GoalClock(tmp_path)
    clock.observe(copy(), at(0))
    clock.observe(copy((3, "01:31", 1)), at(5))
    again = games.GoalClock(tmp_path)
    again.observe(copy((3, "01:32", 1)), at(6))
    assert times(again, (3, "01:32", 1)) == [(at(5), True)]
