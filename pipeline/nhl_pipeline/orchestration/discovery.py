"""Decides which games to ingest today: full-season backfill on the very first run for a
season, otherwise a rolling lookback window (to absorb postponed games, API data lag and stat
corrections). Only games that are officially final (gameState == "OFF") are taken; one already
ingested is taken again only if the NHL has since changed its players' stat lines, so this is
always safe to re-run.
"""

import json
import logging
import os
from datetime import date, datetime, timedelta

from nhl_pipeline.api import boxscore, play_by_play, schedule
from nhl_pipeline.orchestration.logging_utils import needs_ingestion
from nhl_pipeline.orchestration.pipeline import TERMINAL_STAGE

FINAL_STATE = "OFF"
DEFAULT_LOOKBACK_DAYS = 7

log = logging.getLogger("discovery")


def stats_corrected(cursor, nhl_game_id: int) -> bool:
    """Whether the NHL's box score now gives other player stat lines than the one last ingested:
    a stat correction, hours or days after the final (2026-11-02: Sherwood's assist moved to Misa).
    A failed read is no change; the next run asks again."""
    cursor.execute(
        """
        SELECT r.RawJSON FROM Ingestion.RawApiResponses r
        JOIN Game.Games g ON g.GameID = r.GameID
        WHERE g.NHLGameID = ? AND r.EndpointType = 'BOXSCORE'
        """,
        nhl_game_id,
    )
    row = cursor.fetchone()
    if row is None:
        return True
    try:
        now = boxscore.get_boxscore(nhl_game_id)
    except Exception:
        log.exception("Could not check game %s for stat corrections", nhl_game_id)
        return False
    changed = now.get("playerByGameStats") != json.loads(row[0]).get("playerByGameStats")
    if changed:
        log.info("Game %s: stat lines changed since ingestion", nhl_game_id)
    return changed


# What a play is, for "has the NHL changed this game's play-by-play": the event, its time, strength,
# place and people. Deliberately not the highlight-clip fields, which the NHL fills in hours after
# a goal and would make every recent game look corrected.
_PLAY_DETAIL_KEYS = (
    "eventOwnerTeamId", "xCoord", "yCoord", "zoneCode", "shotType", "reason", "typeCode", "descKey",
    "duration", "shootingPlayerId", "scoringPlayerId", "goalieInNetId", "blockingPlayerId",
    "assist1PlayerId", "assist2PlayerId", "hittingPlayerId", "hitteePlayerId", "committedByPlayerId",
    "drawnByPlayerId", "winningPlayerId", "losingPlayerId", "playerId",
)


def _play_fingerprint(pbp: dict) -> list:
    out = []
    for play in pbp.get("plays", []):
        details = play.get("details") or {}
        out.append((
            play.get("eventId"), play.get("typeDescKey"), (play.get("periodDescriptor") or {}).get("number"),
            play.get("timeInPeriod"), play.get("situationCode"),
            tuple(details.get(k) for k in _PLAY_DETAIL_KEYS),
        ))
    return sorted(out, key=lambda r: (r[0] is None, r[0]))


def play_by_play_corrected(cursor, nhl_game_id: int) -> bool:
    """Whether the NHL's play-by-play now differs from the one last ingested: an event added,
    removed or changed with no change to anyone's box-score line, which stats_corrected cannot see
    (2026-27 to Dec 12: 21 of 518 games changed after their last read; plan stat-verification).
    On only with NHL_PRUNE_REMOVED=1, which is what lets the re-read take removed events out.
    A failed read is no change; the next run asks again."""
    if os.environ.get("NHL_PRUNE_REMOVED", "1") != "1":
        return False
    cursor.execute(
        """
        SELECT r.RawJSON FROM Ingestion.RawApiResponses r
        JOIN Game.Games g ON g.GameID = r.GameID
        WHERE g.NHLGameID = ? AND r.EndpointType = 'PLAY_BY_PLAY'
        """,
        nhl_game_id,
    )
    row = cursor.fetchone()
    if row is None:
        return True
    try:
        now = play_by_play.get_play_by_play(nhl_game_id)
    except Exception:
        log.exception("Could not check game %s for play-by-play corrections", nhl_game_id)
        return False
    changed = _play_fingerprint(now) != _play_fingerprint(json.loads(row[0]))
    if changed:
        log.info("Game %s: play-by-play changed since ingestion", nhl_game_id)
    return changed


def _date_range(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def _season_has_any_games(cursor, season_id: int) -> bool:
    cursor.execute("SELECT TOP 1 GameID FROM Game.Games WHERE SeasonID = ?", season_id)
    return cursor.fetchone() is not None


def discover_games(cursor, season_cfg: dict, season_id: int, lookback_days: int = DEFAULT_LOOKBACK_DAYS, backfill: bool = False):
    """Returns a list of (schedule_game_dict, date_str) tuples ready for pipeline.run_game."""
    today = date.today()
    start_cfg = datetime.strptime(season_cfg["StartDate"], "%Y-%m-%d").date()
    end_cfg = datetime.strptime(season_cfg["EndDate"], "%Y-%m-%d").date()

    if backfill or not _season_has_any_games(cursor, season_id):
        start = start_cfg
        end = min(today, end_cfg)
    else:
        start = max(start_cfg, today - timedelta(days=lookback_days))
        end = min(today, end_cfg)

    include_game_types = set(season_cfg.get("IncludeGameTypes", [2]))

    candidates = []
    for day in _date_range(start, end):
        date_str = day.isoformat()
        for game in schedule.get_games_for_date(date_str):
            if game.get("gameState") != FINAL_STATE:
                continue
            if game.get("gameType") not in include_game_types:
                continue
            candidates.append((game, date_str))

    if backfill:
        # Reprocess everything in range unconditionally -- this is how a fix to the
        # parsing/calc logic gets applied to already-ingested games, safe because every
        # write downstream is an upsert.
        return candidates

    return [
        (game, date_str)
        for game, date_str in candidates
        if needs_ingestion(cursor, game["id"], [TERMINAL_STAGE]) or stats_corrected(cursor, game["id"])
        or play_by_play_corrected(cursor, game["id"])
    ]
