"""weekbook: the Week tab's slot picker counts players moving between the slots they are eligible for."""

import weekbook

SLOTS = ["C", "LW", "RW", "F", "D", "F/D", "G"]
ACCEPTS = {"C": frozenset({"C"}), "LW": frozenset({"LW"}), "RW": frozenset({"RW"}),
           "F": frozenset({"C", "LW", "RW"}), "D": frozenset({"D"}),
           "F/D": frozenset({"C", "LW", "RW", "D"}), "G": frozenset({"G"})}
NIGHT = "2026-12-07"


def player(name, positions, free=False, pts=1.0):
    return {"player": name, "positions": positions, "values": {NIGHT: pts}, "nights": [NIGHT],
            "free": free, "clears": None}


def book(players, roster):
    bench = {"nights": [NIGHT], "today": NIGHT, "roster": roster, "room": 1, "moves_left": 7,
             "reserve": {NIGHT: 0}, "costs": {"add": 1, "claim": 1, "drop": 0}, "free_today": False,
             "moves_from": None, "players": {str(q): f for q, f in players.items()}}
    return weekbook.Week(bench, SLOTS, ACCEPTS)


def listed(week, slot, without=None):
    return {f["player_id"] for f in week.picker([], NIGHT, [], without, ACCEPTS[slot], slot)}


def test_open_lw_takes_a_centre_when_the_c_lw_moves_over():
    # Starters: C/LW at C, RW at RW, C at F, D at D and F/D, G. LW is open.
    players = {1: player("CL", "C/LW", pts=5), 2: player("R", "RW"), 3: player("C2", "C", pts=4),
               4: player("D1", "D"), 5: player("D2", "D"), 6: player("G", "G"),
               10: player("FA C", "C", free=True), 11: player("FA D", "D", free=True),
               12: player("FA G", "G", free=True), 13: player("FA LW", "LW", free=True)}
    week = book(players, [1, 2, 3, 4, 5, 6])
    assert listed(week, "LW") == {10, 13}


def test_swapping_out_the_f_lists_defencemen_when_the_f_d_forward_moves_up():
    # Every slot filled, two centres at F and F/D. Swapping out the F: a free D takes F/D and the
    # centre there moves to F; a goalie cannot.
    players = {1: player("C", "C"), 2: player("LW", "LW"), 3: player("RW", "RW"),
               4: player("C2", "C"), 5: player("C3", "C"), 6: player("D", "D"), 7: player("G", "G"),
               10: player("FA D", "D", free=True), 11: player("FA G", "G", free=True),
               12: player("FA LW", "LW", free=True)}
    week = book(players, [1, 2, 3, 4, 5, 6, 7])
    lineup = {p: week.slot_order[j] for j, p in
              weekbook.slots_module.assign(SLOTS, week.values_on(NIGHT, set(week.roster)),
                                           week.eligibility, ACCEPTS).assigned.items()}
    occupant = next(p for p, s in lineup.items() if s == "F")
    assert listed(week, "F", occupant) == {10, 12}


def test_an_open_wing_takes_either_wing_via_the_lw_rw():
    # C at C, C2 at F, the LW/RW at one wing, the other wing open: a free LW or RW takes it (the
    # W moves across when needed); a C or D cannot (C, F, D and F/D are filled by players who
    # cannot move to a wing).
    players = {1: player("C", "C"), 2: player("W", "LW/RW"), 3: player("C2", "C"),
               4: player("D1", "D"), 5: player("D2", "D"), 6: player("G", "G"),
               10: player("FA LW", "LW", free=True), 11: player("FA RW", "RW", free=True),
               12: player("FA C", "C", free=True), 13: player("FA D", "D", free=True)}
    week = book(players, [1, 2, 3, 4, 5, 6])
    open_slots = [week.slot_order[j] for j in weekbook.slots_module.assign(
        SLOTS, week.values_on(NIGHT, set(week.roster)), week.eligibility, ACCEPTS).unfilled]
    assert open_slots in (["LW"], ["RW"])
    assert listed(week, open_slots[0]) == {10, 11}
