"""One team's page (plan team-page, step 2): GET /team/{abbreviation} -- its season against the other
teams, its lines, players and games, and in a league what opponents score against it and who holds
its players. And all of them at once (plan teams-tab, step 1): GET /teams.

    Teams(cards)                     the server's one, on the player page's Cards (its database
                                     connection, its files read once, its injury status)
      .facts(abbreviation, today)    what is the same in every league, kept KEEP_S; None: no such team
      .view(facts, ...)              the page's answer: `facts` priced in a league's scoring, with the
                                     newest plan's owners
      .calendar(today)               every team's games this season, kept KEEP_S
      .everyone(calendar, ...)       GET /teams' answer: each team's place, record, stats with ranks, its
                                     games this fantasy week and next, and in a league what it allows

From the nightly's files (ModelFeatures/build_team_totals.py): every team game's sums (team_totals_*:
the game logs, the fantasy points a team allows) and the ranked stats (team_advanced), the NHL's
standings (team_standings), goalies' games (goalie_starts_*). From the database: who is on the team,
their box scores, the last game's lines, the schedule. All of it is of last night at the latest.

A team is its abbreviation, not an id: Utah has two (2024-25's name and today's).
"""

import datetime as dt
import threading
import time

import pandas as pd
import pyodbc

import corelayer  # noqa: F401 -- Core/ on sys.path
import paths
import roster
from games import lineup_calc
from playercard import KEEP_S, DatabaseDown, holders, plain, points, season_name, season_start, table

LAST_GAMES = 10
NEXT_GAMES = 2                  # who plays a team next, on the Teams tab
LIGHT_NIGHT = 7                 # this many games or fewer: under half the teams play
SKATER_SUMS = ["goals", "assists", "plus_minus", "ppg", "ppp", "shg", "shp", "shots", "hits", "blocks", "pim", "fow", "fol",
               "takeaways", "giveaways"]
GOALIE_SUMS = ["wins", "losses", "ot_losses", "shutouts", "shots_against", "saves", "goals_against"]
SKATERS = ["id", "name", "position", "status", "gp", *SKATER_SUMS, "toi_pg", "pp_toi_pg"]
GOALIES = ["id", "name", "position", "status", "gp", "starts", *GOALIE_SUMS, "sv_pct", "gaa", "gsax"]
LOG = ["game_id", "date", "opp", "home", "result", "us", "them", "shots", "shots_against", "xg", "xga", "cf_pct",
       "high_danger", "high_danger_against", "ppg", "ppg_against", "goalie"]
SIDES = {"L": 0, "C": 1, "R": 2}


class Teams:
    def __init__(self, cards):
        self.cards, self.files = cards, cards.files
        self.kept = {}                          # (abbreviation, day) -> (when read, facts)
        self.dates = None                       # (day, when read, calendar)
        self.lock = threading.Lock()

    def _table(self, name: str) -> pd.DataFrame | None:
        return self.files.read(paths.FEATURES_DIR / f"{name}.parquet")

    # ---------- every team ----------

    def calendar(self, today: dt.date) -> dict:
        """{"season", "teams": {id: abbreviation}, "games": [{date, home_id, away_id}]}: from the
        database's schedule, which follows a game that is moved (the nightly's file is of before the season)."""
        with self.lock:
            hit = self.dates
            if hit and hit[0] == today and time.time() - hit[1] < KEEP_S:
                return hit[2]
        try:
            connection = self.cards.connect()
            try:
                cursor = connection.cursor()
                teams = {t["id"]: t["abbrev"] for t in asked(cursor, TEAMS_SQL)}
                games = asked(cursor, SCHEDULE_SQL, season_start(today))
            finally:
                connection.close()
        except pyodbc.Error as error:
            raise DatabaseDown(f"{type(error).__name__}: {error}") from error
        out = {"season": season_name(season_start(today)), "teams": teams,
               "games": [{**g, "date": plain(g["date"])[:10]} for g in games]}
        with self.lock:
            self.dates = (today, time.time(), out)
        return out

    def everyone(self, calendar: dict, today: dt.date, starts_on: str = "MON", scoreset=None) -> dict:
        """`scoreset` None: no league, so no `facing`. A team's `season` and `last10` are [value, place]
        by `stats`, null before its first game; `games` those of the two weeks and the next NEXT_GAMES."""
        season, names = calendar["season"], calendar["teams"]
        weeks = [[d.isoformat() for d in roster.week_dates(first, starts_on)] for first in (today, today + dt.timedelta(days=7))]
        nights, games = {}, {}                  # {date: games in the league}, {team id: its games}
        for g in calendar["games"]:
            nights[g["date"]] = nights.get(g["date"], 0) + 1
            for us, them, home in ((g["home_id"], g["away_id"], True), (g["away_id"], g["home_id"], False)):
                games.setdefault(us, []).append({"date": g["date"], "opp": names.get(them), "home": home})

        advanced, standings = self._table("team_advanced"), self._table("team_standings")
        stats = [] if advanced is None else [c[:-len("_rank")] for c in advanced if c.endswith("_rank") and c != "points_rank"]
        lines = {} if advanced is None else {(r["span"], r["team_id"]): r for r in advanced[advanced["season"] == season].to_dict("records")}
        places = {} if standings is None else {r["team"]: {k: plain(v) for k, v in r.items() if k != "team"} for r in standings.to_dict("records")}
        allowed = self.allowed(season, scoreset, names) if scoreset is not None else {}

        def team(i: int) -> dict:
            name, line = names[i], lines.get(("season", i))
            ranked = lambda r: r and [[plain(r[s]), plain(r[f"{s}_rank"])] for s in stats]
            ahead = [g["date"] for g in games[i] if g["date"] > today.isoformat()][:NEXT_GAMES]
            return {"team": name, "standing": places.get(name),
                    "gp": plain(line["gp"]) if line else 0, "points": plain(line["points"]) if line else 0,
                    "record": [plain(line[k]) for k in ("wins", "losses", "ot_losses")] if line else [0, 0, 0],
                    "season": ranked(line), "last10": ranked(lines.get(("last10", i))),
                    "facing": {g: list(v[name]) for g, v in allowed.items() if name in v} or None,
                    "games": [g for g in games[i] if weeks[0][0] <= g["date"] <= weeks[1][-1] or g["date"] in ahead]}

        return {"today": today.isoformat(), "season_name": season, "scoring": scoreset is not None, "light": LIGHT_NIGHT,
                "average": {g: round(sum(x for x, _ in v.values()) / len(v), 2) for g, v in allowed.items()} or None,
                "weeks": [{"from": w[0], "to": w[-1], "nights": {d: nights.get(d, 0) for d in w}} for w in weeks],
                "stats": stats, "teams": sorted((team(i) for i in games), key=lambda t: t["team"])}

    # ---------- one team: what is the same in every league ----------

    def facts(self, abbreviation: str, today: dt.date) -> dict | None:
        key = (abbreviation.upper(), today)
        with self.lock:
            hit = self.kept.get(key)
            if hit and time.time() - hit[0] < KEEP_S:
                return hit[1]
        try:
            facts = self._ask(key[0], season_start(today), today)
        except pyodbc.Error as error:
            raise DatabaseDown(f"{type(error).__name__}: {error}") from error
        if facts is not None:                   # there are 32: nothing to push out but older days
            with self.lock:
                self.kept = {k: v for k, v in self.kept.items() if k[1] == today}
                self.kept[key] = (time.time(), facts)
        return facts

    def _ask(self, abbreviation: str, start: int, today: dt.date) -> dict | None:
        season, before = season_name(start), season_name(start - 1)
        connection = self.cards.connect()
        try:
            cursor = connection.cursor()
            ask = lambda sql, *params: asked(cursor, sql, *params)
            teams = {t["id"]: t["abbrev"] for t in ask(TEAMS_SQL)}
            ids = {i for i, name in teams.items() if name == abbreviation}
            schedule = ask(SCHEDULE_SQL, start) if ids else []
            # The id that plays this season.
            team_id = next((g[side] for g in schedule for side in ("home_id", "away_id") if g[side] in ids), None)
            if team_id is None:
                return None
            last = ask(LAST_GAME_SQL, team_id, team_id, start)
            lineup = ask(LINEUP_SQL, last[0]["game_id"], team_id) if last else []
            on_ice = ice_time(ask, last[0], team_id) if last else {}
            people = {p["id"]: p for p in ask(ROSTER_SQL, team_id)}
            # The roster table can miss a player (a call-up, an id new this week): one in the last
            # lineup is on the team unless he has been signed elsewhere since.
            gone = {p["id"] for p in ask(ELSEWHERE_SQL, last[0]["game_id"], team_id, team_id)} if last else set()
            people.update({p["id"]: {k: p[k] for k in ("id", "name", "position")}
                           for p in lineup if p["id"] not in people and p["id"] not in gone})
            skaters = [i for i, p in people.items() if p["position"] != "G"]
            box = (ask(BOX_SQL.format(ids=", ".join("?" * len(skaters))), start, *skaters) if skaters else [])
            log = {s: self._log(s, ids) for s in (season, before)}
            starters = {g["starter_id"] for rows in log.values() for g in rows if g["starter_id"]}
            names = {}
            if starters:
                names = {p["id"]: p["name"] for p in ask(
                    f"SELECT PlayerID AS id, FullName AS name FROM Reference.Players WHERE PlayerID IN ({', '.join('?' * len(starters))})",
                    *starters)}
        finally:
            connection.close()

        for rows in log.values():
            for g in rows:
                g["opp"], g["goalie"] = teams.get(g["opp_id"]), names.get(g["starter_id"])
        a_night = {}
        for g in schedule:
            a_night[g["date"]] = a_night.get(g["date"], 0) + 1
        ours = [{"date": plain(g["date"])[:10], "start_utc": g["start_utc"].isoformat() + "Z" if g["start_utc"] else None,
                 "opp": teams.get(g["away_id"] if g["home_id"] == team_id else g["home_id"]),
                 "home": g["home_id"] == team_id, "light": a_night[g["date"]] <= LIGHT_NIGHT}
                for g in schedule if team_id in (g["home_id"], g["away_id"])]
        return {"abbrev": abbreviation, "season": season, "teams": teams, "ids": ids, "log": log, "schedule": ours,
                "people": people, "skaters": self._skaters(box, season), "goalies": self._goalies(people, season),
                "lines": self._lines(lineup, last[0], teams, team_id, season, on_ice) if last else None}

    def _log(self, season: str, ids: set) -> list:
        """The team's games, newest first, each with what it gave up (the opponent's row)."""
        games = self._table(f"team_totals_{season}")
        if games is None:
            return []
        mine = games[games["team_id"].isin(ids)]
        theirs = games.set_index(["game_id", "team_id"])
        out = []
        for g in mine.to_dict("records"):
            other = theirs.loc[(g["game_id"], g["opp_id"])]
            attempts = g["cf_5v5"] + g["ca_5v5"]
            out.append({
                "game_id": int(g["nhl_game_id"]), "date": g["game_date"].date().isoformat(), "opp_id": g["opp_id"],
                "home": bool(g["is_home"]), "result": g["result"], "us": g["score"], "them": g["opp_score"],
                "shots": g["shots"], "shots_against": other["shots"], "xg": g["xg"], "xga": other["xg"],
                "cf_pct": 100 * g["cf_5v5"] / attempts if attempts else None,
                "high_danger": g["high_danger"], "high_danger_against": other["high_danger"],
                "ppg": g["ppg"], "ppg_against": other["ppg"],
                "starter_id": None if pd.isna(g["starter_id"]) else int(g["starter_id"])})
        return sorted(out, key=lambda g: g["date"], reverse=True)

    def _skaters(self, box: list, season: str) -> dict:
        """{id: {gp, sums, last10 (the sums of his last games), toi_pg, pp_toi_pg}}, with any team this
        season; power-play time the on-ice stats', as on his own page."""
        special = self._table(f"strength_toi_{season}")
        on_ice = {} if special is None else {(p, g): t for p, g, t in zip(special["player_id"], special["game_id"], special["pp_toi"])}
        games = {}
        for r in box:
            games.setdefault(r["id"], []).append(r)
        out = {}
        for i, rows in games.items():           # each player's in date order
            add = lambda part: {k: sum(r[k] or 0 for r in part) for k in SKATER_SUMS}
            recent = rows[-LAST_GAMES:]
            out[i] = {"gp": len(rows), **add(rows), "last10": {"gp": len(recent), **add(recent)},
                      "toi_pg": sum(r["toi"] for r in rows) / len(rows),
                      "pp_toi_pg": sum(on_ice.get((i, r["game_id"]), r["pp_toi"]) for r in rows) / len(rows)}
        return out

    def _goalies(self, people: dict, season: str) -> dict:
        starts, advanced = self.files.read(paths.goalie_starts(season)), self._table(f"advanced_goalies_{season}")
        scales = self._table("player_advanced_goalies")
        out = {}
        for i, p in people.items():
            if p["position"] != "G" or starts is None:
                continue
            rows = starts[(starts["player_id"] == i) & starts["appeared"]]
            if rows.empty:
                continue
            line = {k: float(rows[k].sum()) for k in GOALIE_SUMS}
            line.update({"gp": len(rows), "starts": int(rows["is_starter"].sum()), "toi": float(rows["toi_seconds"].sum())})
            line["sv_pct"] = line["saves"] / line["shots_against"] if line["shots_against"] else None
            line["gaa"] = 3600 * line["goals_against"] / line["toi"] if line["toi"] else None
            if advanced is not None and scales is not None:
                scale = scales.loc[(scales["player_id"] == i) & (scales["season"] == season), "xga_scale"]
                xga = advanced.loc[advanced["player_id"] == i, "xga"].sum()
                line["gsax"] = float(xga * scale.iloc[0] - line["goals_against"]) if len(scale) else None
            out[i] = line
        return out

    def _lines(self, lineup: list, last: dict, teams: dict, team_id: int, season: str, on_ice: dict) -> dict:
        """The last game's lines by even-strength units, `others` (dressed in none of them: a 13th
        forward's shifts, a seventh defenseman, one hurt early), its power plays and penalty kills with
        their share of the time, and who started the last games in goal. Players by id. `toi`: each one's seconds at 5v5,
        on the power play and killing one in that game (ice_time), {} without shifts."""
        order = lambda p: (SIDES.get(p["position"], 3), p["name"])
        units = lambda key, numbers: [u for u in ([p["id"] for p in sorted((p for p in lineup if p[key] == n), key=order)] for n in numbers) if u]
        def special(units, kind, stored, order):
            seconds = lambda p: on_ice[p["id"]][kind] if p["id"] in on_ice else p[stored] or 0
            whole = sum(seconds(p) for p in lineup if p["position"] != "G")       # the unit's share of all its skaters' time
            return [{"players": [p["id"] for p in sorted(unit, key=lambda p: order(p, seconds(p)))],
                     "share": round(100 * sum(map(seconds, unit)) / whole)} for unit in units if unit and whole]
        recent = [g["starter_id"] for g in self._log(season, {team_id})[:LAST_GAMES] if g["starter_id"]]
        return {"date": plain(last["date"])[:10], "home": last["home_id"] == team_id,
                "opp": teams.get(last["away_id"] if last["home_id"] == team_id else last["home_id"]),
                "forwards": units("line", (1, 2, 3, 4)), "pairs": units("pair", (1, 2, 3)), "toi": on_ice,
                "others": [p["id"] for p in sorted(lineup, key=order) if p["line"] is None and p["pair"] is None and p["position"] != "G"],
                "power_plays": special(power_units(lineup), 1, "pp_seconds", lambda p, s: -s),
                "penalty_kills": special(kill_units(lineup), 2, "sh_seconds", lambda p, s: (p["position"] == "D", -s)),
                "goalies": [{"id": i, "starts": recent.count(i)} for i in sorted(set(recent), key=lambda i: (-recent.count(i), recent.index(i)))],
                "goalie_games": len(recent), "names": {p["id"]: p["name"] for p in lineup}}

    # ---------- in a league ----------

    def allowed(self, season: str, scoreset, teams: dict) -> dict:
        """{"F", "D", "G": {team: (fantasy points its opponents' forwards / defensemen score a game, or
        their goalie a start; its place, 1 = the most)}}."""
        games = self._table(f"team_totals_{season}")
        if games is None:
            return {}
        out = {}
        for group, prefix, weights in (("F", "f_", scoreset.skaters), ("D", "d_", scoreset.skaters), ("G", "g_", scoreset.goalies)):
            weights = {f"{prefix}{k}": w for k, w in weights.items() if w}
            if any(k not in games for k in weights):
                continue                        # the league scores a stat the games lack: say nothing
            rows = games.dropna(subset=list(weights))
            mean = sum(rows[k] * w for k, w in weights.items()).groupby(rows["opp_id"]).mean()
            places = mean.rank(method="min", ascending=False)
            out[group] = {teams.get(i): (round(float(v), 2), int(places[i])) for i, v in mean.items()}
        return out

    def view(self, facts: dict, today: dt.date, starts_on: str = "MON", scoreset=None, plan: dict | None = None) -> dict:
        """`scoreset` None: no league, so no fantasy points, `facing`, matchup places or owners."""
        season, me = facts["season"], facts["abbrev"]
        log = facts["log"][season]
        allowed = self.allowed(season, scoreset, facts["teams"]) if scoreset is not None else {}
        facing = {g: {"value": v[me][0], "place": v[me][1], "average": round(sum(x for x, _ in v.values()) / len(v), 2)}
                  for g, v in allowed.items() if me in v}
        played = {g["date"] for g in log}
        coming = [{**g, "matchup": {k: v[g["opp"]][1] for k, v in allowed.items() if g["opp"] in v} or None}
                  for g in facts["schedule"] if g["date"] >= today.isoformat() and g["date"] not in played]
        record = lambda games: [sum(g["result"] == r for g in games) for r in ("W", "L", "OTL")]
        standings = self._table("team_standings")
        place = [] if standings is None else standings[standings["team"] == me].to_dict("records")
        return {
            "team": me, "today": today.isoformat(), "season_name": season, "scoring": scoreset is not None,
            "record": {"all": record(log), "home": record([g for g in log if g["home"]]), "road": record([g for g in log if not g["home"]]),
                       "last10": record(log[:LAST_GAMES])},
            "standing": {k: plain(v) for k, v in place[0].items() if k != "team"} if place else None,
            "stats": self._stats(facts, season),
            "last10_dates": [log[:LAST_GAMES][-1]["date"], log[0]["date"]] if log else None,
            "seasons": self._seasons(facts),
            "facing": facing or None,
            "weeks": self._weeks(facts, today, starts_on),
            "lines": facts["lines"] and {**{k: v for k, v in facts["lines"].items() if k != "names"},
                                         "names": {str(i): n for i, n in facts["lines"]["names"].items()}},
            **self._players(facts, scoreset),
            "owners": self._owners(facts, plan) if scoreset is not None else None,
            "upcoming": coming,
            "log": {s: table(LOG, rows) for s, rows in facts["log"].items()},
        }

    def _stats(self, facts: dict, season: str) -> dict:
        """{"season", "last10": {stat: [value, place, the median team's]}} of the Advanced tab."""
        everyone = self._table("team_advanced")
        out = {}
        for span in ("season", "last10"):
            rows = None if everyone is None else everyone[(everyone["season"] == season) & (everyone["span"] == span)]
            mine = [] if rows is None else rows[rows["team_id"].isin(facts["ids"])].to_dict("records")
            stats = [c[:-len("_rank")] for c in rows if c.endswith("_rank")] if mine else []
            out[span] = {**{s: [plain(mine[0][s]), plain(mine[0][f"{s}_rank"]), plain(rows[s].median())] for s in stats},
                         **{k: plain(mine[0][k]) for k in ("gp", "pp_goals", "pp_opps", "pk_goals_against", "pk_opps")}} if mine else None
        return out

    def _seasons(self, facts: dict) -> dict:
        everyone = self._table("team_advanced")
        if everyone is None:
            return table([], [])
        rows = everyone[everyone["team_id"].isin(facts["ids"]) & (everyone["span"] == "season")].sort_values("season", ascending=False)
        stats = [c[:-len("_rank")] for c in everyone if c.endswith("_rank") and c != "points_rank"]
        return table(["season", "gp", "wins", "losses", "ot_losses", "points", *stats], rows.to_dict("records"))

    def _weeks(self, facts: dict, today: dt.date, starts_on: str) -> list:
        played = {g["date"]: g for g in facts["log"][facts["season"]]}
        out = []
        for first in (today, today + dt.timedelta(days=7)):
            dates = [d.isoformat() for d in roster.week_dates(first, starts_on)]
            games = []
            for g in facts["schedule"]:
                if dates[0] <= g["date"] <= dates[-1]:
                    done = played.get(g["date"])
                    games.append({**g, "played": done is not None,
                                  **({"result": done["result"], "score": f"{plain(done['us'])}-{plain(done['them'])}",
                                      "game_id": done["game_id"]} if done else {})})
            out.append({"from": dates[0], "to": dates[-1], "games": games})
        return out

    def _players(self, facts: dict, scoreset) -> dict:
        """The two tables: everyone who has played this season, and the hurt who have not yet."""
        rows = {"skaters": [], "goalies": []}
        for i, p in facts["people"].items():
            goalie = p["position"] == "G"
            line = facts["goalies" if goalie else "skaters"].get(i)
            status = self.cards.status(i)
            if line is None and status is None:
                continue
            line = line or {"gp": 0, **({"starts": 0} if goalie else {})}
            row = {**line, **p, "status": status}
            if scoreset is not None and line["gp"]:
                weights = scoreset.goalies if goalie else scoreset.skaters
                row["fp"] = points(line, weights)
                row["fp_per_game"] = None if row["fp"] is None else round(row["fp"] / line["gp"], 2)
                if not goalie:
                    recent = points(line["last10"], weights)
                    row["fp_last10"] = None if recent is None else round(recent / line["last10"]["gp"], 2)
            rows["goalies" if goalie else "skaters"].append(row)
        priced = [] if scoreset is None else ["fp", "fp_per_game"]
        rows["skaters"].sort(key=lambda r: (-(r.get("fp") or 0), -r["gp"], r["name"]))
        rows["goalies"].sort(key=lambda r: (-r["starts"], -r["gp"], r["name"]))
        return {"skaters": table([*SKATERS, *priced, *(["fp_last10"] if priced else [])], rows["skaters"]),
                "goalies": table([*GOALIES, *priced], rows["goalies"])}

    @staticmethod
    def _owners(facts: dict, plan: dict | None) -> dict | None:
        """{player id: {team, mine, opponent, waivers, positions}} from the league's newest plan; a
        player it does not know is left out. None before the league has a plan."""
        if plan is None:
            return None
        wanted = set(facts["people"]) | set(facts["lines"]["names"] if facts["lines"] else ())
        return {str(r["player_id"]): {**owner, "waivers": bool(r.get("on_waivers")), "positions": r.get("positions")}
                for owner, rows in reversed(holders(plan)) for r in rows if r["player_id"] in wanted}


def asked(cursor, sql: str, *params) -> list:
    cursor.execute(sql, params)
    names = [c[0] for c in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def ice_time(ask, game: dict, team_id: int) -> dict:
    """{player id: [seconds at 5v5, on the power play, killing one]} for the team's skaters in a game, by who is on the
    ice, as the game's own box score and Lines count them (games.compute_lines): the stored lineups' go
    on past a penalty's end to the next play, a minute at times. {} for a game without shifts."""
    shifts = [s for s in ask(SHIFTS_SQL, game["game_id"]) if s["period"] != lineup_calc.SHOOTOUT_PERIOD]
    total = max((s["period"] for s in shifts), default=0) * lineup_calc.PERIOD_SECONDS
    sides = {t: [set() for _ in range(total)] for t in (game["home_id"], game["away_id"])}
    goalies = {s["id"] for s in shifts if s["position"] == "G"}
    for s in shifts:
        start = (s["period"] - 1) * lineup_calc.PERIOD_SECONDS
        for second in range(start + s["start_s"], min(start + s["end_s"], total)):
            sides[s["team_id"]][second].add(s["id"])
    out = {s["id"]: [0, 0, 0] for s in shifts if s["team_id"] == team_id and s["id"] not in goalies}
    other = next(t for t in sides if t != team_id)
    for us, them in zip(sides[team_id], sides[other]):
        ours, theirs = us - goalies, them - goalies
        # The side a man short has its goalie in: a sixth attacker is no power play.
        kind = (0 if len(ours) >= 5 and len(theirs) >= 5 and us & goalies and them & goalies
                else 1 if len(theirs) <= 4 and len(ours) > len(theirs) and them & goalies
                else 2 if len(ours) <= 4 and len(theirs) > len(ours) and us & goalies else None)
        if kind is not None:
            for p in ours:
                out[p][kind] += 1
    return out


def power_units(lineup: list) -> list:
    """The game's two power-play units. The stored ones group players by time together, which now and
    then cuts five in two (3 and 2, the real second unit left out): then the five most used on the
    power play are the first and the next five the second."""
    stored = [[p for p in lineup if p["pp_unit"] == n] for n in (1, 2)]
    used = sorted((p for p in lineup if p["position"] != "G" and p["pp_seconds"]), key=lambda p: -p["pp_seconds"])
    if len(used) >= 8 and any(len(unit) < 4 for unit in stored):
        return [used[:5], used[5:10]]
    return stored


def kill_units(lineup: list) -> list:
    """The game's two penalty-kill units. One stored short of its four (its players' time together split
    two ways): then the two forwards and two defensemen most used, and the next two of each."""
    stored = [[p for p in lineup if p["pk_unit"] == n] for n in (1, 2)]
    if not any(stored) or all(len(unit) in (0, 4) for unit in stored):
        return stored
    used = lambda defense: [p for p in sorted(lineup, key=lambda p: -(p["sh_seconds"] or 0))
                            if p["sh_seconds"] and p["position"] != "G" and (p["position"] == "D") == defense]
    return [used(False)[a:a + 2] + used(True)[a:a + 2] for a in (0, 2)]


TEAMS_SQL = "SELECT TeamID AS id, Abbreviation AS abbrev FROM Reference.Teams"

SCHEDULE_SQL = """
    SELECT s.GameDate AS date, s.StartTimeUTC AS start_utc, s.HomeTeamID AS home_id, s.AwayTeamID AS away_id
    FROM Reference.Schedule s JOIN Reference.Seasons y ON y.SeasonID = s.SeasonID
    WHERE y.StartYear = ? AND s.GameType = '2' ORDER BY s.GameDate, s.StartTimeUTC"""

LAST_GAME_SQL = """
    SELECT TOP 1 g.GameID AS game_id, g.GameDate AS date, g.HomeTeamID AS home_id, g.AwayTeamID AS away_id
    FROM Game.Games g JOIN Reference.Seasons y ON y.SeasonID = g.SeasonID
    WHERE (g.HomeTeamID = ? OR g.AwayTeamID = ?) AND y.StartYear = ? AND g.GameType = '2'
      AND EXISTS (SELECT 1 FROM Lineups.GameLineups l WHERE l.GameID = g.GameID)
    ORDER BY g.GameDate DESC, g.GameID DESC"""

LINEUP_SQL = """
    SELECT l.PlayerID AS id, p.FullName AS name, l.PositionCode AS position, l.ForwardLine AS line,
           l.DefensePair AS pair, l.PowerPlayUnit AS pp_unit, l.PPSeconds AS pp_seconds,
           l.PenaltyKillUnit AS pk_unit, l.SHSeconds AS sh_seconds
    FROM Lineups.GameLineups l JOIN Reference.Players p ON p.PlayerID = l.PlayerID
    WHERE l.GameID = ? AND l.TeamID = ? AND l.Dressed = 1"""

SHIFTS_SQL = """
    SELECT s.PlayerID AS id, s.TeamID AS team_id, p.PositionCode AS position, s.PeriodNumber AS period,
           s.ShiftStartSeconds AS start_s, s.ShiftEndSeconds AS end_s
    FROM Game.Shifts s JOIN Reference.Players p ON p.PlayerID = s.PlayerID WHERE s.GameID = ?"""

ROSTER_SQL = """
    SELECT DISTINCT h.PlayerID AS id, p.FullName AS name, p.PositionCode AS position
    FROM Reference.PlayerTeamHistory h JOIN Reference.Players p ON p.PlayerID = h.PlayerID
    WHERE h.TeamID = ? AND h.EndDate IS NULL"""

ELSEWHERE_SQL = """
    SELECT DISTINCT l.PlayerID AS id
    FROM Lineups.GameLineups l JOIN Reference.PlayerTeamHistory h ON h.PlayerID = l.PlayerID AND h.EndDate IS NULL
    WHERE l.GameID = ? AND l.TeamID = ? AND h.TeamID <> ?"""

BOX_SQL = """
    SELECT p.PlayerID AS id, p.GameID AS game_id, p.Goals AS goals, p.Assists AS assists, p.PlusMinus AS plus_minus,
           COALESCE(p.PowerPlayGoals, 0) AS ppg, COALESCE(p.PowerPlayGoals, 0) + COALESCE(p.PowerPlayAssists, 0) AS ppp,
           COALESCE(p.ShortHandedGoals, 0) AS shg, COALESCE(p.ShortHandedGoals, 0) + COALESCE(p.ShortHandedAssists, 0) AS shp,
           p.Shots AS shots, p.Hits AS hits, p.Blocks AS blocks, p.PenaltyMinutes AS pim,
           COALESCE(p.FaceoffWins, 0) AS fow, COALESCE(p.FaceoffLosses, 0) AS fol,
           COALESCE(p.Takeaways, 0) AS takeaways, COALESCE(p.Giveaways, 0) AS giveaways,
           p.TimeOnIceSeconds AS toi, COALESCE(p.PowerPlayTOISeconds, 0) AS pp_toi
    FROM Stats.PlayerGameStats p JOIN Game.Games g ON g.GameID = p.GameID JOIN Reference.Seasons y ON y.SeasonID = g.SeasonID
    WHERE y.StartYear = ? AND g.GameType = '2' AND p.TimeOnIceSeconds > 0 AND p.PlayerID IN ({ids})
    ORDER BY g.GameDate, g.GameID"""
