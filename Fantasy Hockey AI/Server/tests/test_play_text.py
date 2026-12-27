"""A game's plays as sentences with their players marked (games.py _play), which the app links."""

from games import Games


class Owners:
    @staticmethod
    def of(player):
        return {1: "me", 3: "opp"}.get(player)


NAMES = {1: "L. Raymond", 2: "S. Edvinsson", 3: "A. Matthews", 4: "J. Woll"}


def play(kind, **details):
    return Games._play({"typeDescKey": kind, "details": {"eventOwnerTeamId": 17, **details}, "timeInPeriod": "01:02", "sortOrder": 5,
                        "periodDescriptor": {"number": 1, "periodType": "REG"}}, NAMES, {17: "DET"}, Owners)


def test_players_are_marked_and_the_sentence_is_whole():
    goal = play("goal", scoringPlayerId=1, assist1PlayerId=2)
    assert goal["text"] == "L. Raymond (S. Edvinsson)" and goal["parts"] == [[1, "L. Raymond"], " (", [2, "S. Edvinsson"], ")"]
    assert goal["owners"] == ["me"] and goal["team"] == "DET"
    shot = play("shot-on-goal", shootingPlayerId=3, shotType="wrist", goalieInNetId=4)
    assert shot["text"] == "A. Matthews, wrist · on net, saved by J. Woll" and shot["parts"][-1] == [4, "J. Woll"]
    assert play("hit", hittingPlayerId=1, hitteePlayerId=3)["parts"] == [[1, "L. Raymond"], " on ", [3, "A. Matthews"]]


def test_a_player_the_feed_does_not_name():
    assert play("goal", scoringPlayerId=1, assist1PlayerId=99)["text"] == "L. Raymond (unassisted)"
    assert play("penalty", descKey="too-many-men", duration=2)["text"] == "bench: too many men, 2 min"
    assert play("stoppage", reason="puck-frozen")["parts"] == ["puck frozen"] and play("period-start")["parts"] == []
