"""Each skater's ice time by team-relative situation (5v5, 5v4, 4v5, ...), from the shift charts.

The strength at every second of a period is read off the shifts themselves -- how many skaters
and goalies each team has on the ice -- rather than off the play-by-play's situationCode, which
only changes at the next recorded play after a penalty starts or ends. Against Natural Stat
Trick (2026-27 to Dec 12, 824 skaters) per-player 5v5 TOI from this method sits a median 0.12
min off theirs (87% within a minute); the play-timeline method (calc.strength_toi) was 3.5 min
off and 1.3% low in total (plan stat-verification, 2026-12-13).

Shifts are half-open [start, end): a player leaving and one arriving at the same second never
overlap. A second with a team at 0 or more than 6 skaters (a recording gap or a too-many-men
blip) is left out of every situation.
"""

import numpy as np


def compute(cursor, game_id: int, situations_by_strength: dict) -> dict:
    """{(PlayerID, TeamID, SituationID): seconds} for every skater with a shift in the game."""
    cursor.execute("SELECT HomeTeamID FROM Game.Games WHERE GameID = ?", game_id)
    home_team_id = cursor.fetchone()[0]
    cursor.execute(
        """
        SELECT sh.PlayerID, sh.TeamID, sh.PeriodNumber, sh.ShiftStartSeconds, sh.ShiftEndSeconds,
               CASE WHEN p.PositionCode = 'G' THEN 1 ELSE 0 END AS IsGoalie
        FROM Game.Shifts sh JOIN Reference.Players p ON p.PlayerID = sh.PlayerID
        WHERE sh.GameID = ? AND sh.ShiftEndSeconds > sh.ShiftStartSeconds
        """,
        game_id,
    )
    shifts = cursor.fetchall()
    by_period: dict = {}
    for s in shifts:
        by_period.setdefault(s.PeriodNumber, []).append(s)

    out: dict = {}
    for period_shifts in by_period.values():
        length = max(s.ShiftEndSeconds for s in period_shifts) + 1
        counts = np.zeros((2, 2, length + 1), dtype=np.int32)   # [home?, goalie?, second]
        for s in period_shifts:
            side = 1 if s.TeamID == home_team_id else 0
            counts[side, s.IsGoalie, s.ShiftStartSeconds] += 1
            counts[side, s.IsGoalie, s.ShiftEndSeconds] -= 1
        counts = counts.cumsum(axis=2)[:, :, :length]
        skaters = counts[:, 0, :]                                 # [away, home] x second
        valid = (skaters >= 1).all(axis=0) & (skaters <= 6).all(axis=0)

        for team_is_home in (0, 1):
            own, opp = skaters[team_is_home], skaters[1 - team_is_home]
            state = np.where(valid, own * 10 + opp, -1)          # e.g. 54 = 5v4 for this team
            states = [st for st in np.unique(state) if st >= 0]
            situation_of = {int(st): situations_by_strength.get((int(st) // 10, int(st) % 10)) for st in states}
            team_shifts = [s for s in period_shifts if (s.TeamID == home_team_id) == bool(team_is_home) and not s.IsGoalie]
            for s in team_shifts:
                seg = state[s.ShiftStartSeconds:min(s.ShiftEndSeconds, length)]
                vals, secs = np.unique(seg[seg >= 0], return_counts=True)
                for v, n in zip(vals, secs):
                    situation_id = situation_of.get(int(v))
                    if situation_id is None:
                        continue
                    key = (s.PlayerID, s.TeamID, situation_id)
                    out[key] = out.get(key, 0) + int(n)
    return out
