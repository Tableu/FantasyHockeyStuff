"""The Players tab (plan players-tab): GET /nhl-players -- every NHL player at once, his season and his
last 10 games: what he has counted, the player page's advanced stats and their percentiles.

    Everyone(files)                  the server's one, on the player pages' files (playercard.Files)
      .players(today)                what is the same in every league: from the nightly's files alone,
                                     built again when one of them changes
      .view(players, plan)           the answer; `plan`: the league's newest, None without one

A player is a row, a stat a column named once: `values` are the counts then the stats, by `columns`;
`percentiles` the stats' alone, by `stats`; a luck stat's `{stat}_usual` (what he normally has, which
its percentile is against) is a column too. Null values: not measured; null percentiles: too few games
to rank. A goalie's last 10 are his last 10 starts, as on his page.
"""

import datetime as dt
import threading

import pandas as pd

import corelayer  # noqa: F401 -- Core/ on sys.path
import livepaths
import paths
import playercard
from playercard import plain, season_name, season_start

SKATER_COUNTS = ["gp", "goals", "assists", "points", "ppp", "shp", "shots", "hits", "blocks", "pim", "toi_pg"]
GOALIE_COUNTS = ["gp", "wins", "losses", "ot_losses", "shutouts", "gaa", "saves"]
SPANS = ("season", "last10")


def number(value, digits=3):
    value = plain(value)
    if not isinstance(value, float):
        return value
    return int(value) if value.is_integer() else round(value, digits)


def skater_counts(r: dict) -> list:
    line = {**r, "points": r["goals"] + r["assists"], "toi_pg": round(r["toi"] / r["gp"])}
    return [number(line[k]) for k in SKATER_COUNTS]


def goalie_counts(games) -> list:
    seconds = games["toi_seconds"].sum()
    return [len(games), *(int(games[k].sum()) for k in ("wins", "losses", "ot_losses", "shutouts")),
            round(float(games["goals_against"].sum()) * 3600 / seconds, 2) if seconds else None, int(games["saves"].sum())]


def ice_time(files, today: dt.date) -> dict:
    """{player id: his ice time a game this season, seconds}: the skaters, as the Players tab counts it."""
    table = files.read(paths.FEATURES_DIR / f"advanced_skaters_{season_name(season_start(today))}.parquet")
    return {} if table is None else {int(i): round(toi / gp) for i, toi, gp in zip(table["player_id"], table["toi"], table["gp"]) if gp}


class Everyone:
    def __init__(self, files):
        self.files = files
        self.kept = None                        # (the tables it was built from, players)
        self.lock = threading.Lock()

    def players(self, today: dt.date) -> dict:
        season = season_name(season_start(today))
        read = lambda name: self.files.read(paths.FEATURES_DIR / f"{name}.parquet")
        tables = [read(n) for n in ("players", "player_teams", "teams", f"advanced_skaters_{season}", f"recent_skaters_{season}",
                                    f"goalie_starts_{season}", "player_advanced_skaters", "player_last10_skaters",
                                    "player_advanced_goalies", "player_last10_goalies")] + [self.files.read(livepaths.injury_status())]
        with self.lock:                         # a table read again is another object
            if self.kept is None or self.kept[0] != season or any(a is not b for a, b in zip(self.kept[1], tables)):
                self.kept = (season, tables, self._build(season, *tables))
            return self.kept[2]

    @staticmethod
    def _build(season, people, signed, teams, counted, recent, starts, skaters, skaters10, goalies, goalies10, injuries) -> dict:
        who = {} if people is None else {r["player_id"]: r for r in people.to_dict("records")}
        names = {} if teams is None else dict(zip(teams["team_id"], teams["team"]))
        team = {} if signed is None else {r["player_id"]: names.get(r["team_id"]) for r in signed.sort_values("start_date").to_dict("records")
                                          if r["season"] == season}
        hurt = {} if injuries is None else {r["player_id"]: playercard.injury_label(r) for r in injuries.to_dict("records")}
        games = {} if starts is None else dict(tuple(starts[starts["appeared"].astype(bool)].groupby("player_id")))

        def rows(table) -> dict:
            if table is None:
                return {}
            return {r["player_id"]: r for r in table[table["season"] == season].to_dict("records")}

        def last_starts(i, line):
            g, first, last = games[i], pd.Timestamp(line["first_date"]), pd.Timestamp(line["last_date"])
            return g[g["is_starter"].astype(bool) & (g["game_date"] >= first) & (g["game_date"] <= last)]

        by_id = lambda table: {} if table is None else {r["player_id"]: r for r in table.to_dict("records")}
        skater_lines = {"season": by_id(counted), "last10": by_id(recent)}

        def group(names_of_counts, advanced, counts) -> dict:
            found = next((r for lines in advanced.values() for r in lines.values()), {})
            stats = [c for c in found if f"{c}_pct" in found]
            usual = [f"{c}_usual" for c in stats if f"{c}_usual" in found]

            def span(which, i):
                line = advanced[which].get(i)
                have = line and counts(which, i, line)
                return have and {"values": have + [number(line.get(s)) for s in stats + usual],
                                 "percentiles": [None if plain(line[f"{s}_pct"]) is None else round(line[f"{s}_pct"]) for s in stats]}

            out = []
            for i in advanced["season"]:
                person, line = who.get(i), span("season", i)
                if person is None or not line:
                    continue
                out.append({"id": int(i), "nhl_id": plain(person["nhl_id"]) and int(person["nhl_id"]), "name": person["name"],
                            "position": person["position"], "team": team.get(i), "status": hurt.get(i),
                            "season": line, "last10": span("last10", i)})
            return {"columns": names_of_counts + stats + usual, "stats": stats, "players": out}

        return {"season_name": season,
                "skaters": group(SKATER_COUNTS, {"season": rows(skaters), "last10": rows(skaters10)},
                                 lambda which, i, _: i in skater_lines[which] and skater_counts(skater_lines[which][i])),
                "goalies": group(GOALIE_COUNTS, {"season": rows(goalies), "last10": rows(goalies10)},
                                 lambda which, i, line: i in games and goalie_counts(games[i] if which == "season" else last_starts(i, line)))}

    @staticmethod
    def view(players: dict, plan: dict | None = None) -> dict:
        """`owners`: {player id: 0 a free agent, 1 yours, else his team's name}, None without a plan;
        a player the league does not list is not in it."""
        owners = None
        if plan is not None:
            owners = {}
            for owner, held in playercard.holders(plan):
                for r in held:
                    owners.setdefault(r["player_id"], 1 if owner["mine"] else owner["team"] or 0)
        return {**players, "owners": owners}
