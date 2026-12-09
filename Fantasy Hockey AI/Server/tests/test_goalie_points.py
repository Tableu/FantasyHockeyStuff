"""A goalie's box line scores what a skater's would too: his assist (the box score has none for him),
from the game's goals, as the platforms score every player by every rule."""
from types import SimpleNamespace

import games


class NoOwners:
    def of(self, nhl_id):
        return None


def test_goalie_assist_scores():
    g = games.Games.__new__(games.Games)
    g.scoreset = SimpleNamespace(skaters={"goals": 4.0, "assists": 2.5, "ppp": 1.0, "pim": 0.2},
                                 goalies={"wins": 3.0, "shutouts": 2.5, "saves": 0.25, "goals_against": -1.0})
    goals = [{"playerId": 1, "strength": "ev", "assists": [{"playerId": 30}, {"playerId": 2}]},
             {"playerId": 1, "strength": "pp", "assists": [{"playerId": 2}]},
             {"playerId": 9, "periodDescriptor": {"periodType": "SO"}, "assists": []}]
    box = {"homeTeam": {"abbrev": "CAR"}, "playerByGameStats": {"homeTeam": {
        "forwards": [{"playerId": 1, "name": {"default": "A"}, "goals": 2, "assists": 0, "points": 2, "sog": 3}],
        "goalies": [{"playerId": 30, "name": {"default": "G"}, "decision": "W", "saves": 14,
                     "goalsAgainst": 0, "shotsAgainst": 14, "pim": 2}]}}}
    players = {p["id"]: p for p in g._box_players(box, "homeTeam", g._special_points(goals), NoOwners())}
    goalie = players[30]
    assert (goalie["assists"], goalie["goals"], goalie["pim"]) == (1, 0, 2)
    assert goalie["fantasy"] == 3.0 + 2.5 + 14 * 0.25 + 2.5 + 2 * 0.2
    # A skater's goals stay the box score's; only his power-play point comes from the goals.
    assert (players[1]["goals"], players[1]["ppp"]) == (2, 1)
    assert players[1]["fantasy"] == 2 * 4.0 + 1.0
