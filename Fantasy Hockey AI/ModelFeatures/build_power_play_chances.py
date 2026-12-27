#!/usr/bin/env python
"""Power-play goals and chances per game, for the team page's PP% and PK% (plan:
~/.claude/plans/team-page.md): the one team stat the database does not hold. From the NHL's
right-rail feed of each game ("1/2", away and home), one read per game, kept for good:

- `data/features/power_play_chances.parquet`: nhl_game_id, away_goals, away_chances, home_goals,
  home_chances. A game it could not read is left out and asked for again on the next run.

Reads only the games it lacks: about 15 a night. It never fails the nightly: with the NHL out of
reach it says so and the page shows a dash for the game's team until a later night.

- `data/features/team_standings.parquet`: each team's place today (division, conference, league,
  streak, last ten), from the NHL's standings; yesterday's stays when they cannot be read.

    python build_power_play_chances.py --season 2023-24 --season 2024-25 --season 2025-26
"""

import argparse
import json
import logging
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import nhlstats_db
import paths
from features import extract

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("power-play-chances")

API = "https://api-web.nhle.com/v1"
AT_ONCE = 6                         # reads side by side
TRIES = 3
SAVE_EVERY = 500                    # a long first run keeps what it has read
COLUMNS = ["nhl_game_id", "away_goals", "away_chances", "home_goals", "home_chances"]
PLACES = {"division": "divisionName", "division_place": "divisionSequence", "conference": "conferenceName",
          "conference_place": "conferenceSequence", "league_place": "leagueSequence", "streak": "streakCode",
          "streak_count": "streakCount"}


def read(url: str) -> dict:
    """The feed's answer; asked again after a pause when the NHL is busy."""
    for attempt in range(TRIES):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
            with urllib.request.urlopen(request, timeout=20) as response:
                return json.load(response)
        except (urllib.error.URLError, TimeoutError, ConnectionError, ValueError) as error:
            if attempt == TRIES - 1 or getattr(error, "code", None) == 404:
                raise
            time.sleep(3 * (attempt + 1))


def chances(feed: dict) -> dict | None:
    """{away_goals, away_chances, home_goals, home_chances} of a game's right-rail feed."""
    row = next((s for s in feed.get("teamGameStats") or [] if s.get("category") == "powerPlay"), None)
    if row is None:
        return None
    try:
        away, home = ([int(n) for n in str(row[side]).split("/")] for side in ("awayValue", "homeValue"))
    except (KeyError, ValueError):
        return None
    # Goals can pass chances: a five-minute major is one chance, however many go in.
    if len(away) != 2 or len(home) != 2:
        return None
    return dict(zip(COLUMNS[1:], (*away, *home)))


def one_game(nhl_game_id: int) -> dict | None:
    try:
        found = chances(read(f"{API}/gamecenter/{nhl_game_id}/right-rail"))
    except Exception as error:  # noqa: BLE001 -- the next run asks again
        log.debug("%s: %s", nhl_game_id, error)
        return None
    return None if found is None else {"nhl_game_id": nhl_game_id, **found}


def standings() -> pd.DataFrame:
    rows = read(f"{API}/standings/now")["standings"]
    return pd.DataFrame([{"team": r["teamAbbrev"]["default"], **{k: r.get(v) for k, v in PLACES.items()},
                          "last_ten": f"{r['l10Wins']}-{r['l10Losses']}-{r['l10OtLosses']}"} for r in rows])


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--season", action="append", required=True, help="Season display name; repeat for several")
    args = parser.parse_args()
    out = paths.ensure(paths.FEATURES_DIR)
    try:
        table = standings()
        if len(table) == 0:
            raise ValueError("no teams in the answer")
        paths.write_parquet(table, out / "team_standings.parquet")
    except Exception as error:  # noqa: BLE001 -- the page keeps yesterday's
        log.warning("standings unread, yesterday's stay: %s: %s", type(error).__name__, error)

    path = out / "power_play_chances.parquet"
    kept = pd.read_parquet(path) if path.exists() else pd.DataFrame(columns=COLUMNS)
    cursor = nhlstats_db.connect().cursor()
    wanted = []
    for season, season_id in extract.season_ids_for(cursor, args.season).items():
        cursor.execute("SELECT NHLGameID FROM Game.Games WHERE SeasonID = ? AND GameType = '2' ORDER BY NHLGameID", season_id)
        wanted += [int(r[0]) for r in cursor.fetchall()]
    missing = sorted(set(wanted) - set(kept["nhl_game_id"].astype(int)))
    got = 0
    for at in range(0, len(missing), SAVE_EVERY):
        with ThreadPoolExecutor(AT_ONCE) as pool:
            rows = [r for r in pool.map(one_game, missing[at:at + SAVE_EVERY]) if r]
        if not rows:
            log.warning("the NHL's game feed gave nothing for %d games: left for the next run", len(missing) - at)
            break
        got += len(rows)
        kept = pd.concat([kept, pd.DataFrame(rows)], ignore_index=True)[COLUMNS].astype(int).sort_values("nhl_game_id")
        paths.write_parquet(kept, path)
    log.info("%d games wanted, %d read now, %d still missing -> %s", len(wanted), got, len(missing) - got, path)


if __name__ == "__main__":
    main()
