"""One player's page (plan player-page, step 3): GET /player/{player_id} -- his season, advanced
stats, game log and career, and in a league what he is worth there and who holds him.

    Cards(connect)                   the server's one: keeps what it read (KEEP_S)
      .facts(player_id, today)       what is the same in every league, or None for no such player;
                                     the database's id or the NHL's (the Games screens have only that)
      .view(facts, ...)              the page's answer: `facts` priced in a league's scoring, with the
                                     newest plan's word on him (fantasy(): owner, rate, rest of season)

From the database (read-only, the app's only screen that asks it): who he is, his team's schedule, a
skater's box scores this season and last, his season totals. From the nightly's files: a goalie's
games (goalie_starts_*, advanced_goalies_*), the advanced stats with percentiles
(player_advanced_*, and over his last 10 player_last10_*; build_player_advanced.py), power-play and short-handed time (strength_toi_*,
advanced_skaters_*: the box scores' own is too high), +/- and faceoff % by season (player_careers).
His injury status is the merged report's (injury_status.parquet, written after each injury
snapshot), the same with a league or without.
The box scores load at 4:00, so tonight's game is not in the log until then.

Tables travel as {"columns": [...], "rows": [[...]]}: a season's log is 82 rows of 25 numbers.
"""

import datetime as dt
import importlib.util
import math
import threading
import time
from collections import OrderedDict

import pandas as pd
import pyodbc

import corelayer  # noqa: F401 -- Core/ on sys.path
import livepaths
import paths
import roster

KEEP_S = 600                    # a player's facts: they change once a night, stat corrections aside
KEEP_PLAYERS = 200
NHL_IDS_FROM = 8_000_000        # the NHL's player ids are 84xxxxx; the database's own stay far below
FIRST_DETAILED = 2023           # box scores (faceoffs, takeaways, PP and SH time) start in 2023-24

SKATER_LOG = ["date", "team", "opp", "home", "result", "score", "goals", "assists", "plus_minus", "ppg", "ppp", "shg",
              "shp", "shots", "hits", "blocks", "pim", "fow", "fol", "takeaways", "giveaways", "toi", "pp_toi",
              "sh_toi", "line", "pair", "pp_unit"]
GOALIE_LOG = ["date", "team", "opp", "home", "result", "score", "started", "wins", "losses", "ot_losses", "shutouts",
              "shots_against", "saves", "goals_against", "xga", "gsax", "toi"]
SKATER_CAREER = ["season", "teams", "gp", "goals", "assists", "plus_minus", "ppg", "ppp", "shg", "shp", "shots",
                 "hits", "blocks", "pim", "fow", "fo_pct", "takeaways", "giveaways", "toi_pg", "pp_toi_pg", "sh_toi_pg"]
GOALIE_CAREER = ["season", "teams", "gp", "starts", "wins", "losses", "ot_losses", "shutouts", "shots_against",
                 "saves", "goals_against", "toi"]
XFP_ACTUAL = ("shp", "shots", "pim", "hits", "blocks")      # taken as they happened
XFP_EXPECTED = {"goals": "x_goals", "assists": "x_assists", "ppp": "x_ppp"}


def model_features_connect():
    """The read-only connection ModelFeatures' scripts use, loaded by path: that folder has its own
    `paths`, which must not shadow Core's here."""
    path = paths.FEATURES_DIR.parents[1] / "nhlstats_db.py"
    spec = importlib.util.spec_from_file_location("model_features_db", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.connect()


def season_name(start: int) -> str:
    return f"{start}-{(start + 1) % 100:02d}"


def season_start(day: dt.date) -> int:
    return day.year if day.month >= 7 else day.year - 1


def plain(value):
    """A database or pandas value as JSON takes it; NaN and NULL are None."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, dt.datetime):
        return value.isoformat()
    if isinstance(value, dt.date):
        return value.isoformat()
    number = float(value)
    if math.isnan(number):
        return None
    return int(number) if number.is_integer() else round(number, 3)


def table(columns: list, rows: list) -> dict:
    return {"columns": columns, "rows": [[plain(r.get(c)) for c in columns] for r in rows]}


def outcome(us, them, last_period) -> str:
    return "W" if us > them else "L" if last_period == "REG" else "OTL"


def total(rows: list, key: str):
    """The sum of a column, None if any game lacks it (a partial sum would read as the total)."""
    values = [r.get(key) for r in rows]
    return None if any(v is None for v in values) else sum(values)


def points(line: dict, weights: dict):
    """`line`'s fantasy points; None when the league scores a stat this season's line lacks."""
    if any(line.get(k) is None for k, w in weights.items() if w):
        return None
    return round(sum(w * line[k] for k, w in weights.items() if w), 2)


class DatabaseDown(Exception):
    """The database did not answer."""


def injury_label(row: dict) -> str | None:
    """A row of injury_status.parquet as the plan labels it: OUT, SUSP, DTD or GTD, None when not hurt."""
    if row["gtd"]:
        return "GTD"
    return None if row["status"] == "ACTIVE" else plain(row["status"])


class Files:
    """The nightly's tables, read again only when the file changes."""

    def __init__(self):
        self.kept = {}
        self.lock = threading.Lock()

    def read(self, path, **how) -> pd.DataFrame | None:
        """The table, or None while there is no such file (before the first nightly)."""
        try:
            stamp = path.stat().st_mtime_ns
        except FileNotFoundError:
            return None
        with self.lock:
            hit = self.kept.get(path)
            if hit is None or hit[0] != stamp:
                hit = self.kept[path] = (stamp, pd.read_parquet(path, **how))
            return hit[1]

    def of(self, path, player_id, **how) -> list:
        """One player's rows, as dicts."""
        rows = self.read(path, **how)
        return [] if rows is None else rows[rows["player_id"] == player_id].to_dict("records")


class Cards:
    def __init__(self, connect=model_features_connect):
        self.connect = connect
        self.files = Files()
        self.kept = OrderedDict()       # (player id, day) -> (when read, facts)
        self.lock = threading.Lock()

    # ---------- what is the same in every league ----------

    def facts(self, player_id: int, today: dt.date) -> dict | None:
        key = (int(player_id), today)
        with self.lock:
            hit = self.kept.get(key)
            if hit and time.time() - hit[0] < KEEP_S:
                self.kept.move_to_end(key)
                return hit[1]
        facts = self._read(int(player_id), today)
        if facts is not None:           # an unknown id is not kept: any number can be asked for
            with self.lock:
                self.kept[key] = (time.time(), facts)
                self.kept.move_to_end(key)
                while len(self.kept) > KEEP_PLAYERS:
                    self.kept.popitem(last=False)
        return facts

    def _read(self, player_id: int, today: dt.date) -> dict | None:
        start = season_start(today)
        try:
            return self._ask(player_id, start, today)
        except pyodbc.Error as error:
            raise DatabaseDown(f"{type(error).__name__}: {error}") from error

    def _ask(self, player_id: int, start: int, today: dt.date) -> dict | None:
        connection = self.connect()
        try:
            cursor = connection.cursor()

            def ask(sql, *params):
                cursor.execute(sql, params)
                names = [c[0] for c in cursor.description]
                return [dict(zip(names, row)) for row in cursor.fetchall()]

            found = ask("""SELECT PlayerID AS player_id, NHLPlayerID AS nhl_id, FullName AS name,
                                  PositionCode AS position, Shoots AS shoots, BirthDate AS birth_date,
                                  HeightInches AS height_in, WeightLbs AS weight_lb
                           FROM Reference.Players
                           WHERE """ + ("NHLPlayerID" if player_id >= NHL_IDS_FROM else "PlayerID") + " = ?", player_id)
            if not found:
                return None
            bio = found[0]
            player_id = int(bio["player_id"])
            goalie = bio["position"] == "G"
            teams = {t["id"]: t["abbrev"] for t in ask("SELECT TeamID AS id, Abbreviation AS abbrev FROM Reference.Teams")}
            log = {}
            for year in (start, start - 1):
                log[season_name(year)] = (self._goalie_log(player_id, season_name(year), teams) if goalie
                                          else self._skater_log(ask(SKATER_LOG_SQL, player_id, year), player_id,
                                                                season_name(year)))
            totals = ask(SEASON_TOTALS_SQL, player_id, 1 if goalie else 0, start)
            details = {} if goalie else {r["year"]: r for r in ask(SEASON_DETAILS_SQL, player_id, start)}
            loaded = ask("SELECT MAX(GameDate) AS day FROM Game.Games")[0]["day"]
            stint = ask("""SELECT TOP 1 TeamID AS id FROM Reference.PlayerTeamHistory
                           WHERE PlayerID = ? AND EndDate IS NULL ORDER BY StartDate DESC""", player_id)
            team_id = stint[0]["id"] if stint else None
            games = [] if team_id is None else ask("""
                SELECT s.GameDate AS date, s.StartTimeUTC AS start_utc, s.HomeTeamID AS home_id, s.AwayTeamID AS away_id
                FROM Reference.Schedule s
                WHERE s.GameType = '2' AND ? IN (s.HomeTeamID, s.AwayTeamID)
                  AND s.GameDate BETWEEN ? AND ? ORDER BY s.GameDate""",
                team_id, today - dt.timedelta(days=7), today + dt.timedelta(days=14))
        finally:
            connection.close()

        for rows in log.values():
            for r in rows:
                if not goalie:
                    r["team"], r["opp"] = teams.get(r["team_id"]), teams.get(r["opp_id"])
                    r["result"] = outcome(r["us"], r["them"], r["last_period"])
                    r["score"] = f"{r['us']}-{r['them']}"
                    r["home"] = bool(r["home"])
        current = log[season_name(start)]
        career = [self._this_season(current, season_name(start), goalie)] if current else []
        career += self._past_seasons(player_id, totals, details, goalie)
        kind = "goalies" if goalie else "skaters"
        advanced = self.files.of(paths.FEATURES_DIR / f"player_advanced_{kind}.parquet", player_id)
        group = "G" if goalie else "D" if bio["position"] == "D" else "F"
        peers = self._peers(self.files.read(paths.FEATURES_DIR / f"player_advanced_{kind}.parquet"),
                            season_name(start), None if goalie else group)
        last10 = paths.FEATURES_DIR / f"player_last10_{kind}.parquet"
        recent = next((r for r in self.files.of(last10, player_id) if r["season"] == season_name(start)), None)
        if recent:
            recent["peers"] = self._peers(self.files.read(last10), season_name(start), None if goalie else group)
        return {"player": {**{k: plain(v) for k, v in bio.items()}, "group": group,
                           "team": teams.get(team_id)},
                "goalie": goalie, "season": season_name(start), "log": log, "career": career,
                "loaded": (plain(loaded) or "")[:10],       # the newest day whose box scores are in
                "advanced": sorted(advanced, key=lambda r: r["season"], reverse=True), "peers": peers,
                "last10": recent,
                "games": [{"date": plain(g["date"])[:10], "start_utc": g["start_utc"].isoformat() + "Z" if g["start_utc"] else None,
                           "opp": teams.get(g["away_id"] if g["home_id"] == team_id else g["home_id"]),
                           "home": g["home_id"] == team_id} for g in games]}

    @staticmethod
    def _peers(everyone, season: str, group: str | None) -> dict | None:
        """Who his percentiles are among: {"count", "medians": {stat: the middle player's}}, the
        ranked players of his group (F or D; None: goalies) that season."""
        if everyone is None:
            return None
        rows = everyone[everyone["season"] == season]
        if group is not None:
            rows = rows[rows["group"] == group]
        ranked = {c: rows.loc[rows[f"{c}_pct"].notna(), c] for c in rows.columns if f"{c}_pct" in rows.columns}
        return {"count": max((len(v) for v in ranked.values()), default=0),
                "medians": {c: plain(v.median()) for c, v in ranked.items()}}

    def _skater_log(self, rows: list, player_id: int, season: str) -> list:
        """The box scores with the on-ice stats' power-play and short-handed time; a game not in the
        file yet (loaded since the nightly) keeps the box score's."""
        on_ice = {r["game_id"]: r for r in self.files.of(paths.FEATURES_DIR / f"strength_toi_{season}.parquet", player_id)}
        for r in rows:
            r.update({k: on_ice[r["game_id"]][k] for k in ("pp_toi", "sh_toi") if r["game_id"] in on_ice})
        return rows

    def _goalie_log(self, player_id: int, season: str, teams: dict) -> list:
        """His appearances from goalie_starts (the shutout rule is its own), each with the model's
        xGA scaled as the season's GSAx is."""
        advanced = {r["game_id"]: r for r in self.files.of(
            paths.FEATURES_DIR / f"advanced_goalies_{season}.parquet", player_id)}
        scale = next((r["xga_scale"] for r in self.files.of(
            paths.FEATURES_DIR / "player_advanced_goalies.parquet", player_id) if r["season"] == season), None)
        rows = []
        for r in self.files.of(paths.goalie_starts(season), player_id):
            if not r["appeared"]:
                continue
            more = advanced.get(r["game_id"])
            xga = more["xga"] * scale if more and scale else None
            rows.append({**r, "date": r["game_date"].date(), "team": teams.get(r["team_id"]),
                         "opp": teams.get(r["opp_team_id"]), "home": bool(r["is_home"]),
                         "result": outcome(r["team_score"], r["opp_score"], r["last_period_type"]),
                         "score": f"{r['team_score']}-{r['opp_score']}", "started": bool(r["is_starter"]),
                         "xga": xga, "gsax": None if xga is None else xga - r["goals_against"],
                         "toi": r["toi_seconds"]})
        return sorted(rows, key=lambda r: r["date"])

    @staticmethod
    def _this_season(log: list, season: str, goalie: bool) -> dict:
        line = {"season": season, "teams": "/".join(dict.fromkeys(r["team"] for r in log)), "gp": len(log)}
        if goalie:
            line["starts"] = sum(r["started"] for r in log)
            return {**line, **{k: total(log, k) for k in GOALIE_CAREER[4:]}}
        line.update({k: total(log, k) for k in SKATER_CAREER[3:] if k in log[0]})
        faced = (line["fow"] or 0) + (total(log, "fol") or 0)
        line["fo_pct"] = 100 * line["fow"] / faced if faced else None
        for k in ("toi", "pp_toi", "sh_toi"):
            seconds = total(log, k)
            line[f"{k}_pg"] = None if seconds is None else seconds / len(log)
        return line

    def _past_seasons(self, player_id: int, totals: list, details: dict, goalie: bool) -> list:
        """The finished seasons, newest first: the NHL's season totals, with +/- and older faceoff %
        from his NHL page (a traded season is a row per team there: +/- adds up, the % does not)."""
        pages = {}
        if not goalie:
            for r in self.files.of(paths.FEATURES_DIR / "player_careers.parquet", player_id,
                                   filters=[("league", "==", "NHL"), ("game_type", "==", 2)]):
                pages.setdefault(r["season"], []).append(r)
        out = []
        for t in totals:
            line = {**t, "season": season_name(t["year"]), "teams": (t["teams"] or "").replace(" ", "").replace(",", "/")}
            if not goalie:
                page, more = pages.get(line["season"], []), details.get(t["year"])
                # The columns are missing from a file built before 2026-12-26.
                line["plus_minus"] = total([{"v": plain(r.get("plus_minus"))} for r in page], "v") if page else None
                if more and t["year"] >= FIRST_DETAILED:
                    line.update({k: more[k] for k in ("fow", "takeaways", "giveaways")})
                    faced = (more["fow"] or 0) + (more["fol"] or 0)
                    line["fo_pct"] = 100 * more["fow"] / faced if faced else None
                    for r in self.files.of(paths.FEATURES_DIR / f"advanced_skaters_{line['season']}.parquet", player_id):
                        line["pp_toi_pg"], line["sh_toi_pg"] = r["pp_toi"] / r["gp"], r["sh_toi"] / r["gp"]
                elif len(page) == 1:
                    share = page[0].get("faceoff_pct")
                    # 0: none taken, or none won; NaN: not on his page.
                    line["fo_pct"] = 100 * share if share and share == share else None
            out.append(line)
        return out

    def status(self, player_id: int) -> str | None:
        """OUT, SUSP, DTD or GTD as the plan labels them, None when he is not reported hurt. Not kept
        with his facts: the file follows the day's injury reports."""
        found = self.files.of(livepaths.injury_status(), player_id)
        return injury_label(found[0]) if found else None

    # ---------- the answer ----------

    def view(self, facts: dict, today: dt.date, starts_on: str = "MON", scoreset=None, plan: dict | None = None,
             photo=lambda nhl_id, team: None) -> dict:
        """`scoreset` None: no league, so no fantasy points and no `fantasy`. `plan`: the league's
        newest, None before it has one."""
        goalie = facts["goalie"]
        weights = None if scoreset is None else scoreset.goalies if goalie else scoreset.skaters
        priced = lambda r: r if weights is None else {**r, "fp": points(r, weights)}
        extra = [] if weights is None else ["fp"]
        player = facts["player"]
        word = None if scoreset is None else fantasy(plan, player["player_id"], goalie)
        current = next((c for c in facts["career"] if c["season"] == facts["season"]), None)
        now = next((r for r in facts["advanced"] if r["season"] == facts["season"]), None)

        season = None
        if current:
            season = {k: plain(v) for k, v in current.items() if k not in ("season", "teams")}
            if weights is not None:
                fp = points(current, weights)
                season["fp"], season["fp_per_game"] = fp, None if fp is None else round(fp / current["gp"], 2)
                season["xfp_per_game"] = None if goalie or now is None else expected_points(now, weights)
        # The page's stats are the columns with a percentile beside them.
        columns = facts["advanced"][0] if facts["advanced"] else {}
        stats = [c for c in columns if f"{c}_pct" in columns]
        # What he normally has in a luck stat, which its percentile is against (build_player_advanced.py).
        usual = lambda r: {c: plain(r.get(f"{c}_usual")) for c in stats if f"{c}_usual" in r}
        ranks = lambda r: {c: None if plain(r[f"{c}_pct"]) is None else round(r[f"{c}_pct"]) for c in stats}
        ten = facts["last10"]
        lead = ["season", "gp"] + (["starts"] if goalie else [])
        return {
            "player": {**player, "photo": photo(player["nhl_id"], player["team"]),
                       "status": self.status(player["player_id"])},
            "goalie": goalie, "today": today.isoformat(), "season_name": facts["season"], "season": season,
            "scoring": weights, "fantasy": word,
            "weeks": weeks(facts, today, starts_on, weights, word),
            "advanced": {"stats": stats,
                         "percentiles": ranks(now) if now else None,
                         "usual": usual(now) if now else None,
                         "peers": facts["peers"],
                         # His last 10 games (a goalie's starts), None before the nightly that adds them.
                         "last10": {"values": {c: plain(ten[c]) for c in stats}, "percentiles": ranks(ten), "usual": usual(ten),
                                    "peers": ten["peers"], "games": plain(ten["starts" if goalie else "gp"]),
                                    "from": plain(ten["first_date"])[:10], "to": plain(ten["last_date"])[:10]} if ten and stats else None,
                         "seasons": table(lead + stats, facts["advanced"])},
            "log": {s: table((GOALIE_LOG if goalie else SKATER_LOG) + extra, [priced(r) for r in reversed(rows)])
                    for s, rows in facts["log"].items()},
            "career": table((GOALIE_CAREER if goalie else SKATER_CAREER) + extra, [priced(r) for r in facts["career"]]),
        }


def expected_points(row: dict, weights: dict):
    """xFP/g: the season's expected goals, assists and PP points (build_player_advanced.py) and the
    other scored stats as they happened, at the league's values."""
    line = {**{k: row[c] for k, c in XFP_EXPECTED.items()}, **{k: row[k] for k in XFP_ACTUAL}}
    fp = points({k: plain(v) for k, v in line.items()}, weights)
    return None if fp is None else round(fp / row["gp"], 2)


def holders(plan: dict) -> list:
    """[({team, mine, opponent}, its players' rows)] of a plan: you, this week's opponent, the free
    agents (team None), every other team. A plan saved before 2026-12-25 lacks the last."""
    return [({"team": plan.get("team"), "mine": True, "opponent": False}, plan.get("roster", [])),
            ({"team": plan.get("opponent"), "mine": False, "opponent": True}, plan.get("opponent_roster", [])),
            ({"team": None, "mine": False, "opponent": False}, plan.get("free_agents", []))] + [
        ({"team": t["team"], "mine": False, "opponent": t["team"] == plan.get("opponent")}, t["players"])
        for t in plan.get("other_rosters", [])]


def fantasy(plan: dict | None, player_id: int, goalie: bool) -> dict | None:
    """The newest plan's word on him: who holds him, his positions and status there, his rate and
    rest of season, and what his coming nights are projected on. None before the league has a plan;
    `owner` None for a player it does not know (not in the league's pool)."""
    if plan is None:
        return None
    owner, row = next(((o, r) for o, rows in holders(plan) for r in rows if r["player_id"] == player_id), (None, None))
    out = {"owner": owner, "plan_day": plan.get("game_date"), "generated_at": plan.get("generated_at")}
    if row is None:
        return out
    out.update({"waivers": bool(row.get("on_waivers")), "on_ir": bool(row.get("on_ir")),
                "positions": row.get("positions"), "status": row.get("status"),
                "ros": row.get("ros_points"), **coming(plan, row, goalie)})
    return out


def coming(plan: dict, row: dict, goalie: bool) -> dict:
    """What night_projection reads of a plan's `row` (the Matchup tab's too, headtohead.py)."""
    out = {"plan_day": plan.get("game_date"), "rate": row.get("rate"), "per_game": row.get("per_game"),
           "tonight": row.get("plays_tonight"), "back": row.get("back")}
    if goalie:
        out["line"] = plan.get("goalie_line")
        out["starts"] = (plan.get("goalie_starts") or {}).get(str(row["player_id"]), {})
    return out


def night_projection(word: dict | None, date: str, goalie: bool) -> dict:
    """{"projected", "start"} for a coming night, 0 on one he is expected to miss (`out`). A skater:
    tonight, the nightly model's points for this game; later, his longer-term rate (the plan's
    `rate`; the user, 2026-12-30) -- the nightly number has that one game's opponent and doubts in
    it. A goalie: his chance to start that night x the league line."""
    if not word or word.get("per_game") is None or date < (word["plan_day"] or ""):
        return {}
    if word["back"] and date < word["back"]:
        return {"projected": 0.0, "start": 0.0 if goalie else None, "out": True}
    tonight = date == word["plan_day"]
    if goalie:
        share = word["tonight"] if tonight else word["starts"].get(date)
        if share is None or word["line"] is None:
            return {}
        return {"projected": round(share * word["line"], 2), "start": round(share, 3)}
    value = word["per_game"] if tonight and not word["back"] else word["rate"]     # hurt: tonight's is 0
    return {} if value is None else {"projected": value, "start": None}


def weeks(facts: dict, today: dt.date, starts_on: str, weights: dict | None, word: dict | None) -> list:
    """This fantasy week and next: his team's games, each played one with his line's points (`played`
    False when he sat), each coming one projected. `total` is the points so far plus the projected."""
    played = {plain(r["date"])[:10]: r for r in facts["log"][facts["season"]]}
    out = []
    for first in (today, today + dt.timedelta(days=7)):
        dates = [d.isoformat() for d in roster.week_dates(first, starts_on)]
        # A past game under another team (traded this week) is in his log, not his team's schedule.
        theirs = {g["date"]: g for g in facts["games"] if dates[0] <= g["date"] <= dates[-1]}
        for date, r in played.items():
            if dates[0] <= date <= dates[-1]:
                theirs[date] = {"date": date, "start_utc": (theirs.get(date) or {}).get("start_utc"),
                                "opp": r["opp"], "home": r["home"]}
        games = []
        for date in sorted(theirs):
            g = dict(theirs[date])
            if date in played:
                g.update({"played": True, "fp": None if weights is None else points(played[date], weights)})
            elif date < today.isoformat():
                # Last night's box scores load at 4:00: until then his game is unknown, not missed.
                g["played"] = False if date <= facts["loaded"] else None
            else:
                g.update(night_projection(word, date, facts["goalie"]))
            games.append(g)
        shown = [g.get("fp", g.get("projected")) for g in games]
        known = [v for v in shown if v is not None]
        out.append({"from": dates[0], "to": dates[-1], "games": games,
                    "total": round(sum(known), 2) if known and weights is not None else None})
    return out


SKATER_LOG_SQL = """
    SELECT g.GameID AS game_id, g.GameDate AS date, p.TeamID AS team_id,
           CASE WHEN g.HomeTeamID = p.TeamID THEN g.AwayTeamID ELSE g.HomeTeamID END AS opp_id,
           CASE WHEN g.HomeTeamID = p.TeamID THEN 1 ELSE 0 END AS home,
           CASE WHEN g.HomeTeamID = p.TeamID THEN g.HomeScore ELSE g.AwayScore END AS us,
           CASE WHEN g.HomeTeamID = p.TeamID THEN g.AwayScore ELSE g.HomeScore END AS them,
           g.LastPeriodType AS last_period, p.Goals AS goals, p.Assists AS assists, p.PlusMinus AS plus_minus,
           COALESCE(p.PowerPlayGoals, 0) AS ppg, COALESCE(p.PowerPlayGoals, 0) + COALESCE(p.PowerPlayAssists, 0) AS ppp,
           COALESCE(p.ShortHandedGoals, 0) AS shg,
           COALESCE(p.ShortHandedGoals, 0) + COALESCE(p.ShortHandedAssists, 0) AS shp,
           p.Shots AS shots, p.Hits AS hits, p.Blocks AS blocks, p.PenaltyMinutes AS pim,
           COALESCE(p.FaceoffWins, 0) AS fow, COALESCE(p.FaceoffLosses, 0) AS fol,
           COALESCE(p.Takeaways, 0) AS takeaways, COALESCE(p.Giveaways, 0) AS giveaways, p.TimeOnIceSeconds AS toi,
           COALESCE(p.PowerPlayTOISeconds, 0) AS pp_toi, COALESCE(p.ShortHandedTOISeconds, 0) AS sh_toi,
           l.ForwardLine AS line, l.DefensePair AS pair, l.PowerPlayUnit AS pp_unit
    FROM Stats.PlayerGameStats p
    JOIN Game.Games g ON g.GameID = p.GameID
    JOIN Reference.Seasons s ON s.SeasonID = g.SeasonID
    LEFT JOIN Lineups.GameLineups l ON l.GameID = p.GameID AND l.PlayerID = p.PlayerID
    WHERE p.PlayerID = ? AND s.StartYear = ? AND g.GameType = '2' AND p.TimeOnIceSeconds > 0
    ORDER BY g.GameDate, g.GameID"""

SEASON_TOTALS_SQL = """
    SELECT s.StartYear AS year, t.TeamAbbrevs AS teams, t.GamesPlayed AS gp, t.Goals AS goals, t.Assists AS assists,
           t.PowerPlayGoals AS ppg, t.PowerPlayPoints AS ppp, t.ShortHandedGoals AS shg, t.ShortHandedPoints AS shp,
           t.Shots AS shots, t.Hits AS hits, t.Blocks AS blocks, t.PenaltyMinutes AS pim,
           t.TOIPerGameSeconds AS toi_pg, t.GamesStarted AS starts, t.Wins AS wins, t.Losses AS losses,
           t.OTLosses AS ot_losses, t.Shutouts AS shutouts, t.ShotsAgainst AS shots_against, t.Saves AS saves,
           t.GoalsAgainst AS goals_against, t.TOISeconds AS toi
    FROM Stats.SeasonTotals t JOIN Reference.Seasons s ON s.SeasonID = t.SeasonID
    WHERE t.PlayerID = ? AND t.IsGoalie = ? AND s.StartYear < ? ORDER BY s.StartYear DESC"""

SEASON_DETAILS_SQL = """
    SELECT s.StartYear AS year, SUM(COALESCE(t.FaceoffWins, 0)) AS fow,
           SUM(COALESCE(t.FaceoffLosses, 0)) AS fol, SUM(COALESCE(t.Takeaways, 0)) AS takeaways,
           SUM(COALESCE(t.Giveaways, 0)) AS giveaways
    FROM Stats.PlayerSeasonStats t JOIN Reference.Seasons s ON s.SeasonID = t.SeasonID
    WHERE t.PlayerID = ? AND s.StartYear < ? GROUP BY s.StartYear"""
