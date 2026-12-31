"""Today's game beside each player on the PC's Roster and Free agents (plan pc-layout.md, step 1).

    of(plan, date, slate)            a function (player id, his team) -> {game, projected, start, out}

`game`: his team's (games.Games.slate), None on a day off or while the NHL cannot be reached (`slate`
None). `projected`: what his own page projects for today (playercard.night_projection); `start`: a
goalie's chance to start; `out`: not expected back by today. What he has scored tonight is GET
/tonight's, which has the players you hold."""

import playercard


def of(plan: dict | None, date: str, slate: dict | None):
    """`plan`: today's own newest plan -- once every game has started the newest is tomorrow's, which
    says nothing of today."""
    rows = {r["player_id"]: r for _, held in playercard.holders(plan) for r in held} if plan else {}

    def one(player_id: int, team: str | None) -> dict:
        out = {"game": (slate or {}).get(team), "projected": None, "start": None, "out": False}
        row = rows.get(player_id)
        if row is None or (slate is not None and out["game"] is None):
            return out
        goalie = row.get("positions") == "G"
        night = playercard.night_projection(playercard.coming(plan, row, goalie), date, goalie)
        return {**out, **night}
    return one
