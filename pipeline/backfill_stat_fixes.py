#!/usr/bin/env python
"""Rebuilds the derived shot stats with the three fixes of plan stat-verification (2026-12-13),
for games already in the database -- no API calls:

  1. on-ice players matched to shot events on start < t <= end (NHL_ONICE_RULE=end),
  2. goalie shots against = shots on goal only (NHL_GOALIE_SA=sog),
  3. xG from the fitted model (XG CalculationVersion fit_v2, ShotModel/models/xg_v2.txt),
  4. ice time in every situation from the shift charts (NHL_ONICE_TOI=1, calc.situation_toi),
  5. scoring / high-danger chances, goalie high-danger, rebound and rush shots against
     (NHL_CHANCES=1, calc.chances),
  7. events the NHL has removed since a game was read are pruned (--prune, from the stored raw
     play-by-play), and each game's stat rows are replaced whole on a rebuild (NHL_PRUNE_REMOVED=1),
  6. +/- from the boxscore (--plus-minus: adds Stats.PlayerGameStats.PlusMinus if missing and fills
     it from the raw BOXSCORE responses stored in Ingestion.RawApiResponses).

Per game: ShotExpectedGoals (fit_v2), PlayOnIcePlayers, PlayerGameOnIceStats,
PlayerGameAdvancedStats, GoalieGameAdvancedStats; each game committed on its own (rerunnable).
--drop-old then deletes the naive_v1 rows of the two XG-keyed tables, which readers that don't
filter by version (ModelFeatures extract.team_games / goalie_games) would otherwise double count.

Built for a scratch copy first: it refuses the live database unless --allow-live.

    set NHLSTATS_DB_NAME=NHLStats_fix
    python backfill_stat_fixes.py --activate            # make fit_v2 the active XG version
    python backfill_stat_fixes.py                        # every game
    python backfill_stat_fixes.py --season 2026-27       # one season
    python backfill_stat_fixes.py --drop-old             # after a full run
    python backfill_stat_fixes.py --plus-minus           # the +/- column and its backfill
"""

import argparse
import logging
import os

os.environ["NHL_ONICE_RULE"] = "end"
os.environ["NHL_GOALIE_SA"] = "sog"
os.environ["NHL_ONICE_TOI"] = "1"
os.environ["NHL_CHANCES"] = "1"
os.environ["NHL_PRUNE_REMOVED"] = "1"

import json  # noqa: E402

from nhl_pipeline import config, db  # noqa: E402
from nhl_pipeline.calc import goalie_stats, individual_stats, on_ice_stats, xg_model  # noqa: E402
from nhl_pipeline.ingest import on_ice  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("backfill_stat_fixes")

FIT_V2_DESCRIPTION = ("LightGBM on unblocked attempts: distance, angle, location, shot type, skaters each side, "
                      "empty nets, previous event (type, team, seconds, distance, x), rebound, rush. "
                      "Fantasy Hockey AI/ShotModel/train_xg.py, fit 2023-24..2025-26.")


def parse_args():
    ap = argparse.ArgumentParser(description="Rebuild on-ice, goalie and xG stats with the stat-verification fixes")
    ap.add_argument("--season", metavar="YYYY-YY")
    ap.add_argument("--activate", action="store_true", help="Add fit_v2 if missing and make it the active XG version")
    ap.add_argument("--drop-old", action="store_true", help="Delete naive_v1 rows from the XG-keyed tables")
    ap.add_argument("--plus-minus", action="store_true", help="Add PlusMinus and fill it from the stored boxscores")
    ap.add_argument("--prune", action="store_true", help="Delete plays no longer in the stored raw play-by-play")
    ap.add_argument("--allow-live", action="store_true", help="Run against the live NHLStats database")
    return ap.parse_args()


def main():
    args = parse_args()
    database = config.load_db_config()["database"]
    if database == "NHLStats" and not args.allow_live:
        raise SystemExit("Refusing the live NHLStats database: set NHLSTATS_DB_NAME to the copy (or pass --allow-live).")
    log.info("database %s, on-ice rule %s, goalie SA %s", database, on_ice.interval_rule(), os.environ["NHL_GOALIE_SA"])
    conn = db.connect()
    cursor = conn.cursor()

    if args.plus_minus:
        plus_minus(conn, cursor, args.season)
        return

    if args.prune:
        prune(conn, cursor, args.season)
        return

    if args.activate:
        cursor.execute("UPDATE Analytics.CalculationVersions SET IsActive = 0 WHERE MetricCode = 'XG'")
        cursor.execute("""
            IF EXISTS (SELECT 1 FROM Analytics.CalculationVersions WHERE MetricCode = 'XG' AND VersionName = 'fit_v2')
                UPDATE Analytics.CalculationVersions SET IsActive = 1 WHERE MetricCode = 'XG' AND VersionName = 'fit_v2'
            ELSE
                INSERT INTO Analytics.CalculationVersions (MetricCode, VersionName, ModelDescription, IsActive)
                VALUES ('XG', 'fit_v2', ?, 1)""", FIT_V2_DESCRIPTION)
        conn.commit()
        log.info("fit_v2 is the active XG version")
        return

    xg_version = db.fetch_scalar(cursor, "SELECT CalculationVersionID FROM Analytics.CalculationVersions "
                                         "WHERE MetricCode = 'XG' AND VersionName = 'fit_v2' AND IsActive = 1")
    if xg_version is None:
        raise SystemExit("fit_v2 is not the active XG version here: run with --activate first.")

    if args.drop_old:
        old = db.fetch_scalar(cursor, "SELECT CalculationVersionID FROM Analytics.CalculationVersions "
                                      "WHERE MetricCode = 'XG' AND VersionName = 'naive_v1'")
        for table in ("Analytics.GoalieGameAdvancedStats", "Analytics.ShotExpectedGoals"):
            while True:
                cursor.execute(f"DELETE TOP (200000) FROM {table} WHERE CalculationVersionID = ?", old)
                n = cursor.rowcount
                conn.commit()
                if n <= 0:
                    break
            log.info("dropped naive_v1 rows from %s", table)
        return

    corsi_version = db.fetch_scalar(cursor, "SELECT CalculationVersionID FROM Analytics.CalculationVersions "
                                            "WHERE MetricCode = 'CORSI' AND IsActive = 1")
    sql = ("SELECT g.GameID, g.NHLGameID FROM Game.Games g JOIN Reference.Seasons s ON s.SeasonID = g.SeasonID "
           "WHERE EXISTS (SELECT 1 FROM Game.Shots sh WHERE sh.GameID = g.GameID)")
    params = []
    if args.season:
        sql += " AND s.DisplayName = ?"
        params.append(args.season)
    cursor.execute(sql + " ORDER BY g.GameDate, g.NHLGameID", params)
    games = cursor.fetchall()
    log.info("%d game(s) to rebuild", len(games))

    failures = 0
    for i, game in enumerate(games, start=1):
        try:
            unmapped: set = set()
            xg_model.run_xg_for_game(cursor, game.GameID, xg_version)
            on_ice.derive_on_ice_players(cursor, game.GameID)
            on_ice_stats.compute_and_store(cursor, game.GameID, corsi_version, xg_version, unmapped)
            individual_stats.compute_and_store(cursor, game.GameID, corsi_version, xg_version, unmapped)
            goalie_stats.compute_and_store(cursor, game.GameID, xg_version, unmapped)
            conn.commit()
        except Exception:
            conn.rollback()
            failures += 1
            log.exception("FAILED game %s", game.NHLGameID)
        if i % 100 == 0:
            log.info("  %d / %d", i, len(games))
    log.info("Done: %d game(s), %d failure(s)", len(games), failures)


def prune(conn, cursor, season):
    from nhl_pipeline.ingest import plays as ingest_plays
    sql = ("SELECT r.GameID, r.RawJSON FROM Ingestion.RawApiResponses r JOIN Game.Games g ON g.GameID = r.GameID "
           "JOIN Reference.Seasons s ON s.SeasonID = g.SeasonID WHERE r.EndpointType = 'PLAY_BY_PLAY'")
    params = []
    if season:
        sql += " AND s.DisplayName = ?"
        params.append(season)
    read = db.connect().cursor()
    read.execute(sql, params)
    games = removed = 0
    touched = []
    while True:
        batch = read.fetchmany(100)
        if not batch:
            break
        for game_id, raw in batch:
            kept = {int(p["eventId"]) for p in json.loads(raw).get("plays", [])}
            n = ingest_plays.prune_removed(cursor, game_id, kept)
            if n:
                removed += n
                touched.append(game_id)
            games += 1
        conn.commit()
    log.info("pruned %d removed play(s) in %d of %d games: %s", removed, len(touched), games, touched[:20])


def plus_minus(conn, cursor, season):
    if db.fetch_scalar(cursor, "SELECT COL_LENGTH('Stats.PlayerGameStats', 'PlusMinus')") is None:
        cursor.execute("ALTER TABLE Stats.PlayerGameStats ADD PlusMinus SMALLINT NULL")
        conn.commit()
        log.info("added Stats.PlayerGameStats.PlusMinus")
    cursor.execute("SELECT NHLPlayerID, PlayerID FROM Reference.Players")
    player_id = dict(cursor.fetchall())
    sql = ("SELECT r.GameID, r.RawJSON FROM Ingestion.RawApiResponses r JOIN Game.Games g ON g.GameID = r.GameID "
           "JOIN Reference.Seasons s ON s.SeasonID = g.SeasonID WHERE r.EndpointType = 'BOXSCORE'")
    params = []
    if season:
        sql += " AND s.DisplayName = ?"
        params.append(season)
    read = db.connect().cursor()   # its own connection: the updates run while this one streams
    read.execute(sql, params)
    def write(pairs):
        updates = []
        for game_id, box in pairs:
            for side in ("homeTeam", "awayTeam"):
                block = (box.get("playerByGameStats") or {}).get(side) or {}
                for group in ("forwards", "defense"):
                    for row in block.get(group, []):
                        pid = player_id.get(row.get("playerId"))
                        if pid is not None and row.get("plusMinus") is not None:
                            updates.append((int(row["plusMinus"]), game_id, pid))
        if updates:
            cursor.fast_executemany = True
            cursor.executemany("UPDATE Stats.PlayerGameStats SET PlusMinus = ? WHERE GameID = ? AND PlayerID = ?", updates)
            cursor.fast_executemany = False
        conn.commit()
        return len(updates)

    games = rows = 0
    while True:
        batch = read.fetchmany(200)
        if not batch:
            break
        rows += write([(game_id, json.loads(raw)) for game_id, raw in batch])
        games += len(batch)
        if games % 1000 < 200:
            log.info("  %d games", games)
    log.info("PlusMinus from stored boxscores: %d games, %d skater rows", games, rows)

    # Games with skater lines but no stored boxscore (the container keeps none from before its seed,
    # 2026-10-12): the NHL's boxscore, fetched. Read-only on the NHL side; ~0.2 s a game.
    from nhl_pipeline.api import boxscore
    missing_sql = ("SELECT g.GameID, g.NHLGameID FROM Game.Games g JOIN Reference.Seasons s ON s.SeasonID = g.SeasonID "
                   "WHERE EXISTS (SELECT 1 FROM Stats.PlayerGameStats p WHERE p.GameID = g.GameID) "
                   "AND NOT EXISTS (SELECT 1 FROM Ingestion.RawApiResponses r WHERE r.GameID = g.GameID AND r.EndpointType = 'BOXSCORE')")
    if season:
        missing_sql += " AND s.DisplayName = ?"
    cursor.execute(missing_sql, params)
    missing = cursor.fetchall()
    fetched = failed = 0
    for game_id, nhl_game_id in missing:
        try:
            rows += write([(game_id, boxscore.get_boxscore(nhl_game_id))])
            fetched += 1
        except Exception:
            failed += 1
            log.exception("boxscore %s", nhl_game_id)
    log.info("PlusMinus from the NHL API: %d games fetched, %d failed; %d skater rows in all", fetched, failed, rows)


if __name__ == "__main__":
    main()
