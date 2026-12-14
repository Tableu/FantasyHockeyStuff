"""Derives Game.PlayOnIcePlayers from Game.Shifts -- NOT separately ingested from the API.
Pure interval-overlap join done set-based in SQL (Shifts.ShiftStart/EndSeconds and
Plays.PeriodTimeSeconds share the same period-elapsed-seconds clock). Scoped to
shot-attempt events since that's all Corsi/Fenwick/on-ice-xG need.

The interval is half-open (start <= t < end). Closing both ends credits the player leaving
the ice *and* the one arriving whenever an event lands exactly on a shift boundary: measured
over 100 games (2026-09-18) that gave 6.104 players per (shot event, team) with 6.65% of
cases above 6, which is impossible outside empty-net play. Half-open gives 5.887 and 0.02%.

A player on the ice at his shift's final second is therefore missed, but at one-second
resolution some convention has to lose: an event exactly at a shift end is far rarer than a
line change at a stoppage, which is what the inclusive version was double-counting.

2026-12-13 (plan stat-verification): that side of the half-open interval is the wrong one for
shot events. A goal -- and any shot that ends in a whistle -- *causes* the line change, so it
lands exactly on the shift end of the players who were on for it and the shift start of the
ones who replace them; start <= t < end credited every such goal to the incoming line. Against
Natural Stat Trick (2026-27 to Dec 12, 824 skaters, 5v5) the stored on-ice GF matched exactly
for 11% of players; start < t <= end matches 100% (GA 99.3%), and on-ice CF/SF go from ~9% to
33-62% exact. NHL_ONICE_RULE=end selects it; the default stays "start" until the fix is cut over
together with the retrained models (the ROS models read on-ice features). Faceoff zone starts
(ModelFeatures extract.zone_starts) rightly keep start <= t < end: the arriving line takes the draw.
"""

import os

_DELETE_SQL = """
    DELETE FROM Game.PlayOnIcePlayers
    WHERE PlayID IN (SELECT PlayID FROM Game.Plays WHERE GameID = ?)
"""

_INSERT_SQL = """
    INSERT INTO Game.PlayOnIcePlayers (PlayID, PlayerID, TeamID, RoleCode)
    SELECT DISTINCT p.PlayID, s.PlayerID, s.TeamID,
           CASE WHEN pl.PositionCode = 'G' THEN 'GOALIE' ELSE 'SKATER' END
    FROM Game.Plays p
    JOIN Game.Shifts s
      ON s.GameID = p.GameID
     AND s.PeriodNumber = p.PeriodNumber
     AND {interval}
    JOIN Reference.Players pl ON pl.PlayerID = s.PlayerID
    WHERE p.GameID = ?
      AND p.EventType IN ('shot-on-goal', 'missed-shot', 'blocked-shot', 'goal')
"""

_INTERVALS = {
    "start": "s.ShiftStartSeconds <= p.PeriodTimeSeconds AND s.ShiftEndSeconds > p.PeriodTimeSeconds",
    "end": "s.ShiftStartSeconds < p.PeriodTimeSeconds AND s.ShiftEndSeconds >= p.PeriodTimeSeconds",
}


def interval_rule() -> str:
    rule = os.environ.get("NHL_ONICE_RULE", "start")
    if rule not in _INTERVALS:
        raise ValueError(f"NHL_ONICE_RULE must be one of {sorted(_INTERVALS)}, not {rule!r}")
    return rule


def derive_on_ice_players(cursor, game_id: int) -> None:
    cursor.execute(_DELETE_SQL, game_id)
    cursor.execute(_INSERT_SQL.format(interval=_INTERVALS[interval_rule()]), game_id)
