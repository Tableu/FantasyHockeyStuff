"""The Matchup tab's players (headtohead.py): each night's projection is his own page's."""

import headtohead

TODAY, LATER = "2026-12-25", "2026-12-26"


def row(player_id, positions="C", **over):
    return {"player_id": player_id, "player": f"Player {player_id} (MTL)", "positions": positions, "rate": 3.0,
            "per_game": 1.0, "plays_tonight": 0.5, "on_ir": False, "status": None, **over}


def days(boxes=None, **over):
    plan = {"game_date": TODAY, "roster": [row(1), row(2), row(3, "G")], "opponent_roster": [row(4), row(5, "G")],
            "lineup_now": [{"player_id": 1, "slot": "C", "mean": 1.1, "p_plays": 0.5}], "goalie_line": 4.0,
            "goalie_starts": {"3": {LATER: 0.25}, "5": {LATER: 0.75}}, **over}
    games = {pid: {"game": {"state": "FUT"}, "line": None} for pid in range(1, 6)}
    out = headtohead.view([TODAY, LATER], TODAY, {TODAY: plan, LATER: plan}, {}, boxes or {TODAY: games, LATER: games})
    return {p["player_id"]: p["days"] for p in out["players"]}


def test_tonight_counts_the_chance_of_playing_once():
    got = days()
    assert got[1][TODAY]["xpts"] == 1.1                      # the lineup's own mean
    assert [got[p][TODAY]["xpts"] for p in (2, 4, 5)] == [1.0, 1.0, 1.0]     # not x 0.5 again
    assert got[4][TODAY]["p_plays"] == 0.5


def test_later_nights_are_the_player_pages():
    got = days()
    assert [got[p][LATER]["xpts"] for p in (1, 2, 4)] == [3.0, 3.0, 3.0]     # both sides alike
    assert (got[3][LATER]["xpts"], got[5][LATER]["xpts"]) == (1.0, 3.0)      # that night's start chance


def test_later_nights_out_or_idle():
    hurt = days(opponent_roster=[row(4, back="2026-12-30")])
    assert hurt[4][LATER]["xpts"] == 0.0
    idle = days(boxes={TODAY: {}, LATER: {}})
    assert idle[1][LATER]["xpts"] is None
