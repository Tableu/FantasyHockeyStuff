"""The Matchup tab's head-to-head (plan app-redesign.md, step 5): every player you and your
opponent held this week, each day's slot, projection, game and points, for the app's Players
view -- the week's points by player, or one day as cards (each with his portrait: server.py adds photo).

    people(plans)                             {player id: {name, player, positions, team, side, goalie}}
    view(dates, today, plans, lineups, boxes, projection)
                                              {days: [{date, state, platform: {me, opp} points}],
                                               columns: {skater, goalie},
                                               players: [{..., days: {date:
                                               {slot, xpts, p_plays, game, points, line}}}]}

A day gone and today: the slots the platform kept (Matchups.day_lineup, both teams), the
projection that day's own plan made. A day ahead: no lineup is set yet, so everyone with a game
plays (IR apart; the user, 2026-10-30), each at what his own page projects for that night
(playercard.night_projection; the user, 2026-12-30), and the day's total is the plan's matchup projection (the roster as it stands, live.py). Points are the NHL
box scores' in the league's scoring (games.Games.day); each day's box line comes along for the
cards' stat tags, the Roster's columns (roster.columns_of).
"""

import playercard
import roster

OUT_OF_LINEUP = ("BN", "IR")


def people(plans: dict) -> dict:
    """Everyone either side held in the week's plans, the latest plan's word on each."""
    out = {}
    for date in sorted(d for d, p in plans.items() if p):
        for side, key in (("me", "roster"), ("opp", "opponent_roster")):
            for r in plans[date].get(key, []):
                short, team = roster.split_name(r["player"])
                out[int(r["player_id"])] = {"player_id": int(r["player_id"]), "player": r["player"], "name": short,
                                            "positions": r["positions"], "team": team, "side": side,
                                            "goalie": r["positions"] == "G", "status": r.get("status")}
    return out


def _plan_slots(plan: dict) -> tuple:
    """(your slot per player from the plan's lineup as it stands -- BN, IR for the rest --, each
    lineup slot's projection and P(plays))."""
    slots, lineup = {}, {}
    for s in plan.get("lineup_now", []):
        if s.get("player_id") is not None:
            slots[int(s["player_id"])] = s["slot"]
            lineup[int(s["player_id"])] = s
    for r in plan.get("roster", []):
        slots.setdefault(int(r["player_id"]), "IR" if r.get("on_ir") else "BN")
    return slots, lineup


def view(dates: list, today: str, plans: dict, lineups: dict, boxes: dict,
         projection: dict | None = None) -> dict:
    """`dates`: the week's days (ISO); `plans`: {date: that day's newest plan, today's for a day
    ahead without one, None}; `lineups`: {date: Matchups.day_lineup's answer or None} for days up
    to today; `boxes`: {date: games.Games.day's players}; `projection`: the
    plan's matchup_projection (each side's nights)."""
    who = people(plans)
    today_slots = None
    players = {pid: {**p, "days": {}} for pid, p in who.items()}
    for date in dates:
        plan = plans.get(date)
        state = "final" if date < today else "today" if date == today else "ahead"
        own_plan = bool(plan) and plan.get("game_date") == date
        mine_slots, mine_lineup = _plan_slots(plan) if plan else ({}, {})
        opp_rows = {int(r["player_id"]): r for r in (plan or {}).get("opponent_roster", [])}
        my_rows = {int(r["player_id"]): r for r in (plan or {}).get("roster", [])}
        got = lineups.get(date)
        if got is not None:
            slots = {"me": got["slots"], "opp": got["opp_slots"]}
        elif state == "ahead" and today_slots is not None:
            slots = today_slots
        else:
            # No platform word: your plan's lineup, your opponent's roster without slots.
            slots = {"me": mine_slots, "opp": {pid: None for pid in opp_rows}}
        if state == "today":
            today_slots = slots
        for pid, p in players.items():
            side_slots = slots[p["side"]]
            if pid not in side_slots:
                continue
            box = (boxes.get(date) or {}).get(pid) or {}
            game, line = box.get("game"), box.get("line")
            r = (my_rows if p["side"] == "me" else opp_rows).get(pid)
            xpts = p_plays = None
            if p["side"] == "me" and own_plan and pid in mine_lineup:
                xpts, p_plays = mine_lineup[pid]["mean"], mine_lineup[pid]["p_plays"]
            elif r is not None and own_plan:
                p_plays = r.get("plays_tonight")
                xpts = r["per_game"] if p_plays else None      # his P(plays) is in it already
            elif r is not None and game:
                xpts = playercard.night_projection(playercard.coming(plan, r, p["goalie"]), date, p["goalie"]).get("projected")
            slot = side_slots[pid]
            if state == "ahead" and slot != "IR":
                slot = None                  # no lineup set yet: he plays if his team does
            p["days"][date] = {"slot": slot, "xpts": xpts, "p_plays": p_plays, "game": game,
                               "points": line["fantasy"] if line else None, "line": line,
                               "counts": slot not in OUT_OF_LINEUP}
    # Each day's points as the platform scored them (the totals; a box score the NHL corrected
    # since can differ from them by a little), where it was read.
    scored = {d: {"me": got["points"], "opp": got["opp_points"]} for d, got in lineups.items() if got is not None}
    nights = {side: ((projection or {}).get(side) or {}).get("nights") or {} for side in ("me", "opp")}
    newest = next((plans[d] for d in sorted(plans, reverse=True) if plans[d]), {})
    return {"columns": roster.columns_of(newest),
            "days": [{"date": d, "state": "final" if d < today else "today" if d == today else "ahead",
                      "platform": scored.get(d),
                      "projected": {"me": nights["me"].get(d), "opp": nights["opp"].get(d)}} for d in dates],
            "players": [p for p in players.values() if p["days"]]}
