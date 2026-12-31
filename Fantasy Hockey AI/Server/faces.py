"""Who the names in a plan's answers are (plan pc-layout.md, Plan): the PC's Plan shows a photo,
positions and a link beside each, and the plan's moves and upgrades have only the name.

    faces(plan, answer, photo)    {"Porter Martone (PHI)": {id, positions, photo}}, for every player
                                  of the plan's lists named anywhere in `answer`
"""

import roster


def _said(answer) -> set:
    """Every string in an answer's values."""
    if isinstance(answer, str):
        return {answer}
    if isinstance(answer, dict):
        answer = answer.values()
    elif not isinstance(answer, (list, tuple)):
        return set()
    return set().union(*map(_said, answer))


def faces(plan: dict, answer, photo=lambda player_id, team: None) -> dict:
    """`photo(player_id, team)`: his headshot's URL, or None. Your own player first, where a free
    agent has the same name and team."""
    said, out = _said(answer), {}
    for r in [*plan.get("roster", []), *plan.get("free_agents", [])]:
        if r["player"] in said and r["player"] not in out:
            out[r["player"]] = {"id": r["player_id"], "positions": r["positions"],
                                "photo": photo(r["player_id"], roster.split_name(r["player"])[1])}
    return out
