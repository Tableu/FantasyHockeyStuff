"""Game.Plays from the play-by-play.

NHL_PRUNE_REMOVED=1 (plan stat-verification, 2026-12-13) also deletes the plays the NHL has since
taken out of the game, with their shots, goals, on-ice players and xG: re-reading a corrected game
used to only add and update, so a removed event stayed forever. In 2026-27 to Dec 12 that left 61
shot attempts (48 at 5v5, in 51 games) that are in neither the stored nor the current feed, most
of the gap between our 5v5 attempts and Natural Stat Trick's. On by default since the cutover
(2026-12-13); NHL_PRUNE_REMOVED=0 turns it off.
"""

import os

from nhl_pipeline import db
from nhl_pipeline.api import field_map


def sync_plays(cursor, game_id: int, plays_raw: list, team_id_by_nhl: dict, player_id_by_nhl: dict) -> dict:
    """Upserts every play for the game. Returns {NHLPlayID: PlayID}."""
    for play in plays_raw:
        f = field_map.play_fields(play)
        db.upsert(
            cursor, "Game.Plays",
            {"GameID": game_id, "NHLPlayID": f["nhl_play_id"]},
            {
                "PeriodNumber": f["period_number"],
                "PeriodTimeSeconds": f["period_time_seconds"],
                "PeriodTimeRemaining": f["period_time_remaining"],
                "EventType": f["event_type"],
                "TeamID": team_id_by_nhl.get(f["team_nhl_id"]),
                "PlayerID": player_id_by_nhl.get(f["player_nhl_id"]),
                "SecondaryPlayerID": player_id_by_nhl.get(f["secondary_player_nhl_id"]),
                "XCoordinate": f["x_coord"],
                "YCoordinate": f["y_coord"],
                "HomeScore": f["home_score"],
                "AwayScore": f["away_score"],
                "StrengthCode": f["strength_code"],
            },
        )

    if os.environ.get("NHL_PRUNE_REMOVED", "1") == "1":
        prune_removed(cursor, game_id, {int(field_map.play_fields(p)["nhl_play_id"]) for p in plays_raw})

    cursor.execute("SELECT NHLPlayID, PlayID FROM Game.Plays WHERE GameID = ?", game_id)
    return {row.NHLPlayID: row.PlayID for row in cursor.fetchall()}


def prune_removed(cursor, game_id: int, kept_nhl_play_ids: set) -> int:
    """Deletes the game's plays whose NHL event id is not in the feed any more, children first.
    Returns how many plays went. An empty feed deletes nothing (a failed read, not a wiped game)."""
    if not kept_nhl_play_ids:
        return 0
    cursor.execute("SELECT PlayID, NHLPlayID FROM Game.Plays WHERE GameID = ?", game_id)
    gone = [r.PlayID for r in cursor.fetchall() if int(r.NHLPlayID) not in kept_nhl_play_ids]
    if not gone:
        return 0
    plays = ",".join(str(int(p)) for p in gone)
    shots = f"SELECT ShotID FROM Game.Shots WHERE PlayID IN ({plays})"
    for sql in (
        f"DELETE FROM Analytics.ShotExpectedGoals WHERE ShotID IN ({shots})",
        f"DELETE FROM Game.Goals WHERE ShotID IN ({shots}) OR PlayID IN ({plays})",
        f"DELETE FROM Game.PlayOnIcePlayers WHERE PlayID IN ({plays})",
        f"DELETE FROM Game.Shots WHERE PlayID IN ({plays})",
        f"DELETE FROM Game.Plays WHERE PlayID IN ({plays})",
    ):
        cursor.execute(sql)
    return len(gone)
