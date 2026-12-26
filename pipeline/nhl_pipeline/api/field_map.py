"""Every raw NHL API field name the pipeline depends on lives here, isolated from the
parsing/ingestion logic, so an API change is a one-file fix. Field names below were
confirmed by curling live endpoints for gameId=2025020740 (MTL @ BUF, 2026-01-15) during
planning -- see the plan doc for the raw samples.
"""

import re

from nhl_pipeline.name_resolver import ascii_fold

# Event types (Plays.EventType / typeDescKey) that represent a shot attempt.
SHOT_ATTEMPT_EVENT_TYPES = {"shot-on-goal", "missed-shot", "blocked-shot", "goal"}


def is_shootout_play(play: dict) -> bool:
    """Shootout attempts are individual 1-on-1 gimmick shots, not real game play -- they
    must not become Shots/Goals rows (they'd inflate Goals beyond the actual final score
    and pollute Corsi/Fenwick/xG). Plays.EventType still records them for a complete raw
    event log; only the Shots/Goals/analytics tables exclude them."""
    return (play.get("periodDescriptor") or {}).get("periodType") == "SO"


def parse_clock(value) -> int | None:
    """'MM:SS' -> elapsed seconds. Used for timeInPeriod, shift start/end/duration, TOI."""
    if not value:
        return None
    parts = str(value).split(":")
    if len(parts) != 2:
        return None
    minutes, seconds = parts
    return int(minutes) * 60 + int(seconds)


# ---------------------------------------------------------------------------
# Schedule: gameWeek[].games[]
# ---------------------------------------------------------------------------

def schedule_game_summary(game: dict) -> dict:
    return {
        "nhl_game_id": game["id"],
        "game_type": game["gameType"],
        "game_state": game["gameState"],
    }


def schedule_game_from_play_by_play(pbp: dict) -> dict:
    """Play-by-play's top-level id/gameType/gameState/homeTeam/awayTeam match the
    schedule endpoint's game-object shape exactly (verified live) -- used by --game-id
    manual runs so they don't need a separate schedule lookup to find the game's date."""
    return {
        "id": pbp["id"],
        "gameType": pbp["gameType"],
        "gameState": pbp["gameState"],
        "homeTeam": pbp["homeTeam"],
        "awayTeam": pbp["awayTeam"],
    }


def team_from_schedule_side(side: dict) -> dict:
    return {
        "nhl_team_id": side["id"],
        "abbreviation": side["abbrev"],
        "team_name": (side.get("commonName") or {}).get("default") or side["abbrev"],
        "location": (side.get("placeName") or {}).get("default"),
    }


# ---------------------------------------------------------------------------
# Play-by-play: rosterSpots[]
# ---------------------------------------------------------------------------

def player_from_roster_spot(spot: dict) -> dict:
    first = (spot.get("firstName") or {}).get("default")
    last = (spot.get("lastName") or {}).get("default")
    full_name = " ".join(p for p in (first, last) if p) or str(spot["playerId"])
    return {
        "nhl_player_id": spot["playerId"],
        "nhl_team_id": spot["teamId"],
        "first_name": first,
        "last_name": last,
        "full_name": full_name,
        "position_code": spot.get("positionCode"),
    }


# ---------------------------------------------------------------------------
# Play-by-play: plays[]
# ---------------------------------------------------------------------------

def _primary_player_id(event_type: str, details: dict):
    if event_type == "goal":
        return details.get("scoringPlayerId")
    if event_type in ("shot-on-goal", "missed-shot", "blocked-shot"):
        return details.get("shootingPlayerId")
    if event_type == "faceoff":
        return details.get("winningPlayerId")
    if event_type == "penalty":
        return details.get("committedByPlayerId")
    if event_type in ("giveaway", "takeaway"):
        return details.get("playerId")
    return None


def _secondary_player_id(event_type: str, details: dict):
    if event_type == "goal":
        return details.get("assist1PlayerId")
    if event_type == "blocked-shot":
        return details.get("blockingPlayerId")
    if event_type == "faceoff":
        return details.get("losingPlayerId")
    if event_type == "penalty":
        return details.get("drawnByPlayerId")
    return None


def play_fields(play: dict) -> dict:
    details = play.get("details") or {}
    event_type = play["typeDescKey"]
    return {
        "nhl_play_id": play["eventId"],
        "period_number": play["periodDescriptor"]["number"],
        "period_time_seconds": parse_clock(play.get("timeInPeriod")),
        "period_time_remaining": parse_clock(play.get("timeRemaining")),
        "event_type": event_type,
        "team_nhl_id": details.get("eventOwnerTeamId"),
        "player_nhl_id": _primary_player_id(event_type, details),
        "secondary_player_nhl_id": _secondary_player_id(event_type, details),
        "x_coord": details.get("xCoord"),
        "y_coord": details.get("yCoord"),
        "home_score": details.get("homeScore"),
        "away_score": details.get("awayScore"),
        "strength_code": play.get("situationCode"),
        "home_defending_side": play.get("homeTeamDefendingSide"),
    }


def shot_fields(play: dict) -> dict:
    details = play.get("details") or {}
    event_type = play["typeDescKey"]
    is_goal = event_type == "goal"
    shooter_id = details.get("scoringPlayerId") if is_goal else details.get("shootingPlayerId")
    return {
        "team_nhl_id": details.get("eventOwnerTeamId"),
        "shooter_nhl_player_id": shooter_id,
        "goalie_nhl_player_id": details.get("goalieInNetId"),
        "period_number": play["periodDescriptor"]["number"],
        "period_time_seconds": parse_clock(play.get("timeInPeriod")),
        "shot_event_type": event_type,
        "shot_type": details.get("shotType"),
        "x_coord": details.get("xCoord"),
        "y_coord": details.get("yCoord"),
        "is_goal": is_goal,
        "is_blocked": event_type == "blocked-shot",
        "is_missed": event_type == "missed-shot",
        "strength_code": play.get("situationCode"),
        "home_defending_side": play.get("homeTeamDefendingSide"),
        "home_score": details.get("homeScore"),
        "away_score": details.get("awayScore"),
    }


def goal_fields(play: dict) -> dict:
    details = play.get("details") or {}
    return {
        "team_nhl_id": details.get("eventOwnerTeamId"),
        "scoring_nhl_player_id": details.get("scoringPlayerId"),
        "assist1_nhl_player_id": details.get("assist1PlayerId"),
        "assist2_nhl_player_id": details.get("assist2PlayerId"),
        "goalie_nhl_player_id": details.get("goalieInNetId"),
        "period_number": play["periodDescriptor"]["number"],
        "period_time_seconds": parse_clock(play.get("timeInPeriod")),
        "strength_code": play.get("situationCode"),
        "home_score": details.get("homeScore"),
        "away_score": details.get("awayScore"),
        "highlight_clip_id": details.get("highlightClip"),
        "discrete_clip_id": details.get("discreteClip"),
        "clip_sharing_url": details.get("highlightClipSharingUrl"),
    }


# ---------------------------------------------------------------------------
# Boxscore: playerByGameStats.{homeTeam,awayTeam}.{forwards,defense,goalies}[]
# ---------------------------------------------------------------------------

def skater_boxscore_fields(row: dict) -> dict:
    return {
        "nhl_player_id": row["playerId"],
        "position_code": row.get("position"),
        "goals": row.get("goals"),
        "assists": row.get("assists"),
        "points": row.get("points"),
        "shots": row.get("sog"),
        "hits": row.get("hits"),
        "blocks": row.get("blockedShots"),
        "giveaways": row.get("giveaways"),
        "takeaways": row.get("takeaways"),
        "penalty_minutes": row.get("pim"),
        "time_on_ice_seconds": parse_clock(row.get("toi")),
        "power_play_goals": row.get("powerPlayGoals"),
        "plus_minus": row.get("plusMinus"),
    }


def goalie_boxscore_fields(row: dict) -> dict:
    """`decision` is present only on the two goalies of record, which is exactly the
    semantics we want: the NHL assigns it, so there is nothing to derive or approximate."""
    return {
        "nhl_player_id": row["playerId"],
        "position_code": row.get("position") or "G",
        "shots_against": row.get("shotsAgainst"),
        "saves": row.get("saves"),
        "goals_against": row.get("goalsAgainst"),
        "decision": row.get("decision"),
        "is_starter": row.get("starter"),
        "penalty_minutes": row.get("pim"),
        "time_on_ice_seconds": parse_clock(row.get("toi")),
    }


def normalize_decision(decision, last_period_type):
    """A loss in a game that reached overtime is an overtime loss, always.

    The feed disagrees with itself about this once in a while. Game 2023021166
    (2024-03-30) reports gameOutcome.lastPeriodType = 'OT', both goalies logged 63 minutes,
    and the losing goalie's decision came back as 'L' rather than 'O'. One game in 3,936 --
    but the rule is exceptionless (if a game reaches overtime both teams have already banked
    a standings point), and under a typical fantasy scoring system the difference between a
    loss and an overtime loss is worth more than a goal, so it is worth reconciling rather
    than storing faithfully-wrong.

    Only ever promotes 'L' to 'O'. A win stays a win, and a decision the feed left absent
    stays absent.
    """
    if decision == "L" and last_period_type and last_period_type != "REG":
        return "O"
    return decision


def game_outcome_fields(box: dict) -> dict:
    """gameOutcome tells us whether a result was settled in regulation, overtime or a
    shootout -- the difference between a goalie's loss and his overtime loss."""
    outcome = box.get("gameOutcome") or {}
    return {
        "last_period_type": outcome.get("lastPeriodType"),
        "overtime_periods": outcome.get("otPeriods"),
    }


# ---------------------------------------------------------------------------
# Shift charts: data[]
# ---------------------------------------------------------------------------

def shift_fields(row: dict) -> dict:
    return {
        "nhl_player_id": row["playerId"],
        "nhl_team_id": row["teamId"],
        "period_number": row["period"],
        "shift_start_seconds": parse_clock(row.get("startTime")),
        "shift_end_seconds": parse_clock(row.get("endTime")),
        "duration_seconds": parse_clock(row.get("duration")),
    }


# ---------------------------------------------------------------------------
# Draft: draft/picks/{year}/all -> picks[]
# ---------------------------------------------------------------------------

def draft_pick_fields(pick: dict) -> dict:
    first = (pick.get("firstName") or {}).get("default")
    last = (pick.get("lastName") or {}).get("default")
    full_name = " ".join(p for p in (first, last) if p) or None
    return {
        "first_name": first,
        "last_name": last,
        "full_name": full_name,
        "position_code": pick.get("positionCode"),
        "height_inches": pick.get("height"),
        "weight_lbs": pick.get("weight"),
        "team_abbrev": pick.get("teamAbbrev"),
        "overall_pick": pick.get("overallPick"),
        "round_number": pick.get("round"),
    }


# ---------------------------------------------------------------------------
# Player search: search.d3.nhle.com/api/v1/search/player -> [ {...}, ... ]
# ---------------------------------------------------------------------------

def player_search_result_fields(result: dict) -> dict:
    return {
        "nhl_player_id": int(result["playerId"]),
        "name": result.get("name"),
        "position_code": result.get("positionCode"),
        "team_abbrev": result.get("teamAbbrev"),
        "height_inches": result.get("heightInInches"),
        "weight_lbs": result.get("weightInPounds"),
    }


# ---------------------------------------------------------------------------
# Player landing: api-web.nhle.com/v1/player/{playerId}/landing -> { ... }
# ---------------------------------------------------------------------------

# The keys worth keeping from a ~30 KB payload that is mostly career stats and awards.
# ingest/player_bio.py archives exactly these, so the bio columns, the draft details and the
# career lines can be re-derived without another API call. `seasonTotals` -- every season in
# every league (AHL, CHL, NCAA, Europe, the NHL), regular season and playoffs -- is the rookie
# prior's input (a player with little NHL history has a minor-league one); it is kept trimmed to
# CAREER_KEYS by career_rows.
PLAYER_LANDING_KEYS = ("playerId", "isActive", "firstName", "lastName", "position",
                       "birthDate", "birthCity", "birthCountry", "heightInInches",
                       "weightInPounds", "shootsCatches", "draftDetails", "currentTeamAbbrev",
                       "seasonTotals")
CAREER_KEYS = ("season", "sequence", "leagueAbbrev", "gameTypeId", "gamesPlayed", "goals",
               "assists", "points", "pim", "plusMinus", "faceoffWinningPctg")


def career_rows(season_totals) -> list:
    """A landing payload's seasonTotals, one row per (season, team, league, game type) with only
    CAREER_KEYS and the team's name -- the counting stats every league reports, and the +/- and
    faceoff % (0-1) that NHL rows carry, which Stats.SeasonTotals has not (the player page's Career)."""
    rows = []
    for row in season_totals or []:
        kept = {k: row[k] for k in CAREER_KEYS if k in row}
        kept["teamName"] = (row.get("teamName") or {}).get("default")
        rows.append(kept)
    return rows


def player_bio_fields(payload: dict) -> dict:
    """Reference.Players columns from a player landing payload -- only the ones present, so an
    upsert can never overwrite a known value with null."""
    from datetime import date

    out = {}
    if payload.get("birthDate"):
        out["BirthDate"] = date.fromisoformat(str(payload["birthDate"])[:10])
    if payload.get("heightInInches"):
        out["HeightInches"] = float(payload["heightInInches"])
    if payload.get("weightInPounds"):
        out["WeightLbs"] = float(payload["weightInPounds"])
    shoots = str(payload.get("shootsCatches") or "")[:1].upper()
    if shoots in ("L", "R"):
        out["Shoots"] = shoots
    return out


# ---------------------------------------------------------------------------
# ESPN fantasy: games/fhl/seasons/{year}/players -> [ {...}, ... ]
# ---------------------------------------------------------------------------

# ESPN's roster "lineup slot" IDs (eligibleSlots), NOT the same enum as defaultPositionId --
# verified live: only the concrete positions are meaningful eligibility facts, the rest
# (3=flex Forward, 6=UTIL, 7=Bench, 8=IR, ...) are roster-management slots implied by having
# one of the concrete positions, not separate eligibility information.
ESPN_SLOT_POSITION = {0: "C", 1: "LW", 2: "RW", 4: "D", 5: "G"}


def espn_player_fields(player: dict) -> dict:
    return {
        "espn_player_id": player["id"],
        "full_name": player.get("fullName"),
        "average_draft_position": (player.get("ownership") or {}).get("averageDraftPosition"),
        "position_codes": [ESPN_SLOT_POSITION[s] for s in player.get("eligibleSlots", []) if s in ESPN_SLOT_POSITION],
    }


# ---------------------------------------------------------------------------
# Yahoo fantasy (public draft-analysis API): league/{game_key}.l.public/players -> player{}
# ---------------------------------------------------------------------------

# eligible_positions also carries roster-status flags like "IR" alongside real positions --
# verified live -- so this filters down to the concrete on-ice positions only, same reasoning
# as ESPN_SLOT_POSITION above.
YAHOO_POSITION_CODES = {"C", "LW", "RW", "D", "G"}


def yahoo_player_fields(player: dict) -> dict:
    average_pick = (player.get("draft_analysis") or {}).get("average_pick")
    try:
        adp = float(average_pick)
    except (TypeError, ValueError):
        adp = None  # Yahoo's own "-" placeholder for a player with no ADP yet
    return {
        "full_name": (player.get("name") or {}).get("full"),
        "average_draft_position": adp,
        "position_codes": [
            e["position"] for e in player.get("eligible_positions", [])
            if e.get("position") in YAHOO_POSITION_CODES
        ],
    }


# ---------------------------------------------------------------------------
# Fleaflicker: FetchPlayerListing -> players[] (players[].proPlayer)
# ---------------------------------------------------------------------------

def fleaflicker_player_fields(player: dict) -> dict:
    pro_player = player.get("proPlayer") or {}
    return {
        "fleaflicker_player_id": pro_player.get("id"),
        "full_name": pro_player.get("nameFull"),
        "position_codes": pro_player.get("positionEligibility") or [],
    }


# ---------------------------------------------------------------------------
# Fantrax: fxea/general/{getPlayerIds, getLeagueInfo, getAdp}
# ---------------------------------------------------------------------------

def _fantrax_full_name(raw_name: str) -> str | None:
    last, _, first = (raw_name or "").partition(", ")
    return f"{first} {last}".strip() if first else (last or None)


def fantrax_name_fields(player: dict) -> dict:
    """One entry from getPlayerIds' {id: {...}} map."""
    return {"full_name": _fantrax_full_name(player.get("name"))}


def fantrax_position_codes(eligible_pos: str) -> list:
    """One entry's `eligiblePos` value from getLeagueInfo's playerInfo map, e.g. "LW,C"."""
    return [p.strip() for p in (eligible_pos or "").split(",") if p.strip()]


# ---------------------------------------------------------------------------
# Schedule: schedule/{date} -> gameWeek[].games[]
# ---------------------------------------------------------------------------

def schedule_row_fields(game: dict, game_date: str) -> dict:
    return {
        "nhl_game_id": game["id"],
        "game_type": game.get("gameType"),
        "game_date": game_date,
        "start_time_utc": game.get("startTimeUTC"),
        "home_nhl_team_id": game["homeTeam"]["id"],
        "away_nhl_team_id": game["awayTeam"]["id"],
        "game_state": game.get("gameState"),
    }


# ---------------------------------------------------------------------------
# NHL Injury Viz: "Extract"."Extract" rows (see api/nhl_injury_viz.py)
# ---------------------------------------------------------------------------

_INJURY_VIZ_NAME_SUFFIX_RE = re.compile(r"\s*\(([^)]{1,3})\)\s*$")
_INJURY_VIZ_RETIRED_RE = re.compile(r'\s*"?retired"?\s*$', re.IGNORECASE)


def _injury_viz_name(last_first: str) -> tuple:
    """'Gustafsson, Erik (2)' -> ('Erik Gustafsson (2)', 'Erik', 'Gustafsson', 'Erik Gustafsson').
    The suffix stays on the raw name (it's what makes two same-named players distinct rows in
    the source) but comes off the search name and the first/last split. raw_name and
    search_name are ASCII-folded: they're VARCHAR match keys (alias/unresolved/spell rows) and
    the NHL search query, and a character outside Latin-1 ('Bļugers') would otherwise be
    best-fit-mapped on insert ('Blugers') and then never match its own stored row. First/last
    keep their accents, same as NHL-sourced Reference.Players rows."""
    suffix_match = _INJURY_VIZ_NAME_SUFFIX_RE.search(last_first or "")
    bare = _INJURY_VIZ_NAME_SUFFIX_RE.sub("", last_first or "").strip()
    last, _, first = bare.partition(", ")
    search_name = ascii_fold(f"{first} {last}".strip() if first else last)
    raw_name = f"{search_name} ({suffix_match.group(1)})" if suffix_match else search_name
    return raw_name, (first or None), (last or None), search_name


def _injury_viz_season(season: str) -> tuple:
    """'2025/26' -> (20252026, '2025-26', False); '2019/20 (playoffs+)' -> (..., True)."""
    is_playoffs = "playoff" in season.lower()
    start_year = int(season[:4])
    end_year = start_year + 1
    return int(f"{start_year}{end_year}"), f"{start_year}-{str(end_year)[2:]}", is_playoffs


def injury_viz_row_fields(row: dict) -> dict:
    raw_name, first_name, last_name, search_name = _injury_viz_name(row.get("Player2") or row.get("Player"))
    nhl_season_id, season_display, is_playoffs = _injury_viz_season(row["Season"])
    position = (row.get("Position") or "").strip()
    is_retired = bool(_INJURY_VIZ_RETIRED_RE.search(position))
    return {
        "raw_team": row.get("Team"),
        "raw_name": raw_name,
        "search_name": search_name,
        "first_name": first_name,
        "last_name": last_name,
        "position_group": (_INJURY_VIZ_RETIRED_RE.sub("", position)[:1] or None),
        "is_retired_contract": is_retired,
        "nhl_season_id": nhl_season_id,
        "season_display": season_display,
        "is_playoffs": is_playoffs,
        "injury_type": row.get("Injury Type"),
        "injury_type_group": row.get("Injury type group"),
        "games_missed": row.get("Games Missed"),
        "start_game": row.get("Start"),
        "end_game": row.get("End"),
        "cap_hit": row.get("Cap Hit"),
    }
