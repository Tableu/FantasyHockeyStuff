"""The names in the Plan's answers with their id, positions and photo (faces.py; plan pc-layout.md)."""

import faces

PLAN = {"roster": [{"player_id": 1, "player": "Sebastian Aho (CAR)", "positions": "C"}],
        "free_agents": [{"player_id": 2, "player": "Porter Martone (PHI)", "positions": "RW"},
                        {"player_id": 3, "player": "Not Named (BOS)", "positions": "D"},
                        {"player_id": 4, "player": "Sebastian Aho (CAR)", "positions": "D"}]}


def test_everyone_named_and_no_one_else():
    answer = {"nights": [{"cells": [{"player": "Sebastian Aho (CAR)", "pts": 1.5}, {"player": None}]}],
              "today": [{"add": "Porter Martone (PHI)", "drop": "Gone Fishing (NYI)"}]}
    got = faces.faces(PLAN, answer, lambda player_id, team: f"{team}/{player_id}.png")
    assert got == {"Sebastian Aho (CAR)": {"id": 1, "positions": "C", "photo": "CAR/1.png"},
                   "Porter Martone (PHI)": {"id": 2, "positions": "RW", "photo": "PHI/2.png"}}


def test_a_plan_without_lists():
    assert faces.faces({}, {"today": [{"add": "Porter Martone (PHI)"}]}) == {}
