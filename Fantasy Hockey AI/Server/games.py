"""The live games view's data (Fantasy Hockey Phone App Plan, Phase 5b): tonight's games, the goal
feed and each game's lines, from the NHL's public feeds, held in memory only -- nothing goes to the
database.

    Feeds          one shared copy of each NHL response. A JSON feed is fetched again only once the
                   NHL's cache says its copy expired (Cache-Control max-age less the Age header,
                   about 20 s), and only when someone asks: a game nobody is watching is not
                   fetched. A finished game is fetched once more, then kept.
    FeedStore      the server's feeds, shared by every league it plans: a game is fetched once
                   however many leagues (and windows) watch it
    Owners         which fantasy team holds each NHL player, from the league's newest plan (your roster,
                   your opponent's) and players.parquet's NHL ids (ModelFeatures/build_players.py)
    games(date)    a day's games (score/now, or score/{date} for another day of the week): score,
                   period, clock, your players and your opponent's on each
    goals()        every goal today, newest first by when it was scored (GoalClock), with the
                   fantasy points it earned each owner
    GoalClock      when each goal was scored: the NHL's feeds carry only the game clock, so the
                   server notes when a goal first appears in score/now (watch_loop reads it every
                   cache window while games are on), and estimates it from puck drop for a goal it
                   could not have seen arrive (scored before it first looked at that game)
    tonight()      every player you and your opponent hold: his game today and, once it starts,
                   his box-score line with fantasy points (the app's Roster screen)
    day(date, held) the same for another day's games (score/{date}), for the Roster's day picker
    games_on(date) how many games that day (the Players filter)
    game(id)       one game: line score, shots by period, team stats, box score with fantasy
                   points, the plays after a sortOrder
    lines(id)      each team's forward lines, defence pairs and special-teams units as used, from
                   the NHL's HTML time-on-ice reports (about once a minute) and the play-by-play's
                   who was on the ice each second -- the nightly lineup build's clustering (pipeline
                   nhl_pipeline/calc/lineups.py) over the last 10 minutes of 5v5 and the game so far

Fantasy points follow the league's scoring (Settings/scoring): skaters from the box score, with
power-play and shorthanded points from each goal's strength; goalies' saves and goals against as
they happen, and the win, loss, overtime loss and shutout once the NHL records the decision.
"""

import datetime as dt
import json
import re
import sys
import threading
import time
from collections import Counter, defaultdict
from email.utils import formatdate
from pathlib import Path

import pandas as pd
import requests

PIPELINE = Path(__file__).resolve().parents[2] / "pipeline"
if str(PIPELINE) not in sys.path:
    sys.path.insert(0, str(PIPELINE))

from nhl_pipeline.api import html_shift_report  # noqa: E402
from nhl_pipeline.calc import lineups as lineup_calc  # noqa: E402

API = "https://api-web.nhle.com/v1"
USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"
DEFAULT_MAX_AGE_S = 20          # a JSON response without Cache-Control
REPORT_INTERVAL_S = 60          # the HTML TOI reports change about once a minute; never asked faster
FEED_IDLE_S = 3 * 3600          # a feed nobody asked about for this long is dropped
FINAL_RECHECK_S = 1800          # a final game's copy is read again this often: the NHL corrects stats later
FINAL_STATES = {"OFF", "FINAL"}
# OVER: the last horn has gone, the game not yet official -- still watched and fetched as live,
# never cached as final (the box score can still change).
LIVE_STATES = {"LIVE", "CRIT", "OVER"}
# A goal's wall-clock time when the server could not see it arrive, estimated from puck drop --
# about 8 minutes to the first faceoff, 37 minutes of real time per 20-minute period, 18 between.
FIRST_FACEOFF_S, PERIOD_REAL_S, INTERMISSION_S = 8 * 60, 37 * 60, 18 * 60
RECENT_5V5_S = 600              # the lines' recent window: the last 10 minutes of 5v5
MIN_UNIT_S = lineup_calc.MIN_SPECIAL_TEAMS_SECONDS   # shared ice a unit needs before it is shown
PERIOD_S = lineup_calc.PERIOD_SECONDS
CORRECTION_S = 60   # a corrected goal's clock time moves by seconds; two real goals 60 s apart are rare
FORWARDS = set(lineup_calc.FORWARD_POSITIONS)
STRENGTHS = {"ev": "EV", "pp": "PP", "sh": "SH"}
TEAM_SUFFIX = re.compile(r"\(([A-Z]{2,3})\)\s*$")


def mugs(day: dt.date) -> str:
    """Where the season's headshots are: {this}{team}/{NHL id}.png."""
    start = day.year if day.month >= 7 else day.year - 1
    return f"https://assets.nhle.com/mugs/nhl/{start}{start + 1}/"


def headshot(nhl_id, team, day: dt.date):
    """The NHL's photo of him for the season and team (assets.nhle.com, as score/now's mugshot
    links them); None without either. One just traded may have none under his new team yet: the
    app shows his initials when it cannot load."""
    if nhl_id is None or not team:
        return None
    return f"{mugs(day)}{team}/{int(nhl_id)}.png"


WATCH_LIVE_S = 20               # score/now's cache window, while a game is on or about to start
WATCH_IDLE_S = 300              # otherwise
WATCH_LEAD = dt.timedelta(minutes=30)


def clock(seconds: int) -> str:
    return f"{seconds // 60}:{seconds % 60:02d}"


def situation(feed: dict) -> dict | None:
    """A live game's man advantage, from the feed's situation code (away goalie, away skaters, home
    skaters, home goalie, e.g. "1451"): {"team", "kind": "pp" | "pulled", "skaters": [its, theirs],
    "left": the power play's time left}. A pulled goalie wins over a power play (6v4 is "pulled");
    even strength (5v5, 4v4, 3v3) is None, as is a game not on the ice."""
    if feed.get("gameState") not in ("LIVE", "CRIT") or (feed.get("clock") or {}).get("inIntermission"):
        return None
    sit = feed.get("situation") or {}
    code = str(sit.get("situationCode") or "")
    if len(code) != 4 or not code.isdigit():
        return None
    away_goalie, away, home, home_goalie = map(int, code)
    teams = {"away": (sit.get("awayTeam") or {}).get("abbrev") or (feed.get("awayTeam") or {}).get("abbrev"),
             "home": (sit.get("homeTeam") or {}).get("abbrev") or (feed.get("homeTeam") or {}).get("abbrev")}
    if away_goalie != home_goalie:
        side = "away" if not away_goalie else "home"
        kind = "pulled"
    elif away != home:
        side = "away" if away > home else "home"
        kind = "pp"
    else:
        return None
    mine, theirs = (away, home) if side == "away" else (home, away)
    return {"team": teams[side], "kind": kind, "skaters": [mine, theirs],
            "left": sit.get("timeRemaining") if kind == "pp" else None}


def mmss(text) -> int:
    minutes, seconds = (text or "0:00").split(":")
    return int(minutes) * 60 + int(seconds)


class Feed:
    """One NHL response, shared by every caller. JSON: fetched again once the NHL's cache copy has
    expired. HTML (the TOI reports): at most once a REPORT_INTERVAL_S, asking with
    If-Modified-Since so an unchanged page costs little. A final game's: once a FINAL_RECHECK_S,
    for stat corrections."""

    def __init__(self, url, html=False):
        self.url, self.html = url, html
        self.body, self.final = None, False
        self.expires = 0.0
        self.checked = 0.0              # when the NHL was last asked (monotonic)
        self.modified = None            # the HTML page's Last-Modified
        self.fetched_at = None
        self.as_of = None               # UTC moment the NHL made the copy held (now less its Age)
        self.version = 0                # bumped whenever the body changes
        self.used = time.monotonic()
        self.lock = threading.Lock()

    def get(self):
        self.used = now = time.monotonic()
        with self.lock:
            if self.body is not None and (now < self.expires or (self.final and now - self.checked < FINAL_RECHECK_S)):
                return self.body
            self.checked = now
            try:
                self._fetch()
            except requests.RequestException:
                if self.body is None:
                    raise
                self.expires = time.monotonic() + 5        # keep the last copy, try again soon
            return self.body

    def _fetch(self):
        headers = {"User-Agent": USER_AGENT}
        if self.html and self.modified:
            headers["If-Modified-Since"] = self.modified
        response = requests.get(self.url, headers=headers, timeout=20)
        self.fetched_at = dt.datetime.now()
        if response.status_code == 304:
            self.expires = time.monotonic() + REPORT_INTERVAL_S
            return
        response.raise_for_status()
        if self.html:
            response.encoding = "utf-8"
            body = response.text
            self.modified = response.headers.get("Last-Modified") or formatdate(usegmt=True)
            self.expires = time.monotonic() + REPORT_INTERVAL_S
        else:
            body = response.json()
            match = re.search(r"max-age=(\d+)", response.headers.get("Cache-Control", ""))
            max_age = int(match.group(1)) if match else DEFAULT_MAX_AGE_S
            age = int(response.headers.get("Age", "0") or 0)
            self.expires = time.monotonic() + max(1, max_age - age)
            self.as_of = dt.datetime.now(dt.timezone.utc) - dt.timedelta(seconds=age)
        if body != self.body:
            self.body = body
            self.version += 1


def decided(box) -> bool:
    """Whether a box score has both teams' goalie decisions (W, and L or O)."""
    stats = box.get("playerByGameStats", {})
    return all(any(p.get("decision") for p in stats.get(side, {}).get("goalies", []))
               for side in ("awayTeam", "homeTeam"))


def goal_key(game, goal) -> str:
    return (f"{game['id']}:{(goal.get('periodDescriptor') or {}).get('number')}:"
            f"{goal.get('timeInPeriod')}:{goal.get('playerId')}")


def estimated_time(game, goal) -> dt.datetime:
    """When a goal was scored, from puck drop and its period and game clock."""
    start = dt.datetime.fromisoformat(game["startTimeUTC"].replace("Z", "+00:00"))
    number = (goal.get("periodDescriptor") or {}).get("number", 1)
    seconds = (FIRST_FACEOFF_S + (number - 1) * (PERIOD_REAL_S + INTERMISSION_S)
               + mmss(goal.get("timeInPeriod")) * PERIOD_REAL_S / PERIOD_S)
    return start + dt.timedelta(seconds=seconds)


class GoalClock:
    """When each of the day's goals was scored, kept in <directory>/goal_times_<date>.json so a
    restart keeps them. A goal that appears in score/now after the server has already looked at
    its game is timed by the copy it appeared in (the NHL's copy time, about 20-40 s after the
    goal); one already there at the first look is estimated (estimated_time) and marked so."""

    def __init__(self, directory):
        self.directory = Path(directory)
        self.day, self.games, self.times = None, set(), {}
        self.lock = threading.Lock()

    def _path(self, day):
        return self.directory / f"goal_times_{day}.json"

    def _load(self, day):
        self.day, self.games, self.times = day, set(), {}
        path = self._path(day)
        if path.exists():
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.games = set(saved.get("games", []))
            self.times = {k: (dt.datetime.fromisoformat(v[0]), bool(v[1])) for k, v in saved.get("goals", {}).items()}

    def observe(self, data, as_of):
        """Note every goal in a score/now copy made at `as_of` (UTC)."""
        day = data.get("currentDate")
        if not day:
            return
        with self.lock:
            if day != self.day:
                self._load(day)
            changed = False
            for game in data.get("games", []):
                first_look = game["id"] not in self.games
                keys = {goal_key(game, goal) for goal in game.get("goals", [])}
                # Goals this game had that this copy doesn't: a goal the NHL has since corrected
                # (its clock time or scorer; Raymond 2026-12-11 went 08:45 -> 08:46 -> 08:48 over
                # 23 minutes) shows up under a new key and takes its old time, not the correction's.
                vanished = [k for k in self.times if k.startswith(f"{game['id']}:") and k not in keys]
                for goal in game.get("goals", []):
                    key = goal_key(game, goal)
                    if key not in self.times:
                        before = None if first_look else self._corrected_from(goal, vanished)
                        if before:
                            vanished.remove(before)
                            self.times[key] = self.times.pop(before)
                        else:
                            self.times[key] = ((estimated_time(game, goal), False) if first_look or as_of is None
                                               else (as_of, True))
                        changed = True
                if first_look:
                    self.games.add(game["id"])
                    changed = True
            if changed:
                self.directory.mkdir(parents=True, exist_ok=True)
                self._path(day).write_text(json.dumps({
                    "games": sorted(self.games),
                    "goals": {k: [t.isoformat(), seen] for k, (t, seen) in self.times.items()}}),
                    encoding="utf-8")

    @staticmethod
    def _corrected_from(goal, vanished):
        """The vanished key (same game) a new goal is a correction of: same period, clock within
        CORRECTION_S, the nearest one. None when there's none: a goal of its own."""
        period = (goal.get("periodDescriptor") or {}).get("number")
        at = mmss(goal.get("timeInPeriod"))
        near = []
        for k in vanished:
            _, k_period, k_min, k_sec, _ = k.split(":")
            gap = abs(int(k_min) * 60 + int(k_sec) - at)
            if k_period == str(period) and gap <= CORRECTION_S:
                near.append((gap, k))
        return min(near)[1] if near else None

    def time_of(self, game, goal) -> tuple:
        """(UTC time, whether it was seen arriving)."""
        with self.lock:
            found = self.times.get(goal_key(game, goal))
        return found if found else (estimated_time(game, goal), False)


class FeedStore:
    """Every Feed the server holds, by URL; one a day nobody asks about is dropped. Its GoalClock
    times the day's goals for every league."""

    def __init__(self, goal_times_dir):
        self.feeds: dict[str, Feed] = {}
        self.lock = threading.Lock()
        self.clock = GoalClock(goal_times_dir)

    def score_now(self) -> dict:
        """Today's scoreboard. score/now stays on yesterday's games until the NHL rolls it over,
        some time into the day (yesterday's finals shown until today's games start, 2026-12-07);
        while its currentDate is behind the local day and no game on it is in play, today's
        score/{date} is read instead -- "in play", not "unfinished": a postponed game never
        finishes. A game still on past midnight Pacific (overtime, a delay) keeps yesterday's
        scoreboard until it ends, so it stays shown and its goals timed."""
        feed = self.feed(f"{API}/score/now")
        data = feed.get()
        today = dt.date.today()
        current = data.get("currentDate")
        if (current and dt.date.fromisoformat(current) < today
                and not any(g.get("gameState") in LIVE_STATES for g in data.get("games", []))):
            feed = self.feed(f"{API}/score/{today.isoformat()}")
            data = feed.get()
        self.clock.observe(data, feed.as_of)
        return data

    def watch_loop(self):
        """Read score/now every cache window while a game is on or starts within WATCH_LEAD, so
        each goal is timed as it arrives whether or not anyone is watching; every few minutes
        otherwise. Runs on its own thread for the server's life."""
        while True:
            pause = WATCH_IDLE_S
            try:
                data = self.score_now()
                now = dt.datetime.now(dt.timezone.utc)
                for game in data.get("games", []):
                    start = dt.datetime.fromisoformat(game["startTimeUTC"].replace("Z", "+00:00"))
                    if game.get("gameState") in LIVE_STATES or (
                            game.get("gameState") not in FINAL_STATES and start - now <= WATCH_LEAD):
                        pause = WATCH_LIVE_S
                        break
            except Exception as error:  # noqa: BLE001 -- a missed look; the next one tries again
                print(f"goal watch failed: {type(error).__name__}: {error}", file=sys.stderr)
                pause = WATCH_LIVE_S
            time.sleep(pause)

    def feed(self, url, html=False) -> Feed:
        with self.lock:
            now = time.monotonic()
            for stale in [u for u, f in self.feeds.items() if now - f.used > FEED_IDLE_S]:
                del self.feeds[stale]
            if url not in self.feeds:
                self.feeds[url] = Feed(url, html)
            return self.feeds[url]


class Owners:
    """Which fantasy team holds each NHL player: yours and your opponent's, from the newest plan."""

    def __init__(self, newest_plan, scoreset):
        self.newest_plan, self.scoreset = newest_plan, scoreset
        self.key, self.by_nhl, self.names, self.teams = None, {}, {}, {}
        self.players_mtime, self.nhl_ids = None, {}
        self.held = []                  # every owned player: {player_id, nhl_id, owner, team}
        self.lineup = set()             # your lineup as it stands (the plan's lineup_now), player ids

    def _nhl_ids(self, players_path):
        mtime = players_path.stat().st_mtime
        if mtime != self.players_mtime:
            players = pd.read_parquet(players_path, columns=["player_id", "nhl_id"])
            self.nhl_ids = dict(zip(players["player_id"].astype(int), players["nhl_id"].astype(int)))
            self.players_mtime = mtime
        return self.nhl_ids

    def refresh(self, players_path):
        path = self.newest_plan()
        # No plan: nobody owned, and the players file is not needed (nor read: the public view's).
        key = (path, path.stat().st_mtime, players_path.stat().st_mtime) if path else "no plan"
        if key == self.key:
            return
        self.key, self.by_nhl, self.teams = key, {}, {"me": [], "opp": []}
        self.names = {"me": "you", "opp": "opponent"}
        self.held, self.lineup = [], set()
        if path is None:
            return
        plan = json.loads(path.read_text(encoding="utf-8"))
        self.names = {"me": plan.get("team") or "you", "opp": plan.get("opponent") or "opponent"}
        self.lineup = {s["player_id"] for s in plan.get("lineup_now", []) if s.get("player_id") is not None}
        ids = self._nhl_ids(players_path)
        for owner, roster in (("me", plan.get("roster", [])), ("opp", plan.get("opponent_roster", []))):
            for r in roster:
                nhl = ids.get(int(r["player_id"])) if r.get("player_id") is not None else None
                if nhl is not None:
                    self.by_nhl[nhl] = owner
                match = TEAM_SUFFIX.search(r.get("player", ""))
                if match:
                    self.teams[owner].append(match.group(1))
                if r.get("player_id") is not None:
                    self.held.append({"player_id": int(r["player_id"]), "nhl_id": nhl, "owner": owner,
                                      "team": match.group(1) if match else None})

    def of(self, nhl_id):
        return self.by_nhl.get(nhl_id)

    def count(self, owner, team_abbrevs) -> int:
        return sum(1 for t in self.teams.get(owner, []) if t in team_abbrevs)


class Games:
    """The live view for one league: the shared feeds, seen through its owners and scoring.
    `scoreset` None (and `newest_plan` giving None): the view for a caller with no league
    (2026-12-25) -- nobody owned, no fantasy points (`fantasy` None in the box, every answer
    says `"fantasy": False`)."""

    def __init__(self, newest_plan, scoreset, players_path, store: FeedStore):
        self.scoreset, self.players_path, self.store = scoreset, players_path, store
        self.owners = Owners(newest_plan, scoreset)
        self.lines_cache = {}           # game id -> (feed versions, result, owners' key)

    @property
    def fantasy(self) -> bool:
        return self.scoreset is not None

    # ---------- feeds ----------

    def feed(self, url, html=False) -> Feed:
        return self.store.feed(url, html)

    def score_now(self) -> dict:
        return self.store.score_now()

    def game_feed(self, game_id, part) -> dict:
        feed = self.feed(f"{API}/gamecenter/{game_id}/{part}")
        body = feed.get()
        # Polled less only once this copy is itself final (the scoreboard's word only for a part
        # with no game state, the right rail): the scoreboard can say the game is over while the
        # box score is still the last minute's, without the goalies' decisions (2026-10-24: a
        # shutout win frozen at 59:13 with no W or SO).
        final = body["gameState"] in FINAL_STATES if "gameState" in body else self._is_final(game_id)
        if final and (part != "boxscore" or decided(body)):
            feed.final = True
        return body

    def _is_final(self, game_id) -> bool:
        game = self._score_game(game_id)
        return game is not None and game.get("gameState") in FINAL_STATES

    def _score_game(self, game_id, date=None):
        """The game in score/now -- or, `date` given, in that day's score/{date} (a game from another
        day: its goals' strengths, for power-play and shorthanded points)."""
        data = self.score_now() if date is None else self.feed(f"{API}/score/{date}").get()
        return next((g for g in data.get("games", []) if g["id"] == game_id), None)

    def _owners(self):
        self.owners.refresh(self.players_path)
        return self.owners

    # ---------- fantasy points ----------

    def _points(self, stats: dict, goalie: bool) -> float | None:
        if not self.fantasy:
            return None
        weights = self.scoreset.goalies if goalie else self.scoreset.skaters
        return round(sum(w * stats.get(k, 0) for k, w in weights.items()), 2)

    def _special_points(self, goals) -> dict:
        """{nhl_id: {"ppp": n, "shp": n, "goals": n, "assists": n}} from the score feed's goals: the
        power-play and shorthanded points by strength (the box score has neither), and the goals
        and assists, which a goalie's box line lacks (the shootout's goal is none)."""
        counts = defaultdict(lambda: {"ppp": 0, "shp": 0, "goals": 0, "assists": 0})
        for g in goals:
            if (g.get("periodDescriptor") or {}).get("periodType") == "SO":
                continue
            assists = [a.get("playerId") for a in g.get("assists", [])]
            counts[g.get("playerId")]["goals"] += 1
            for player in assists:
                counts[player]["assists"] += 1
            key = {"pp": "ppp", "sh": "shp"}.get(g.get("strength"))
            if key:
                for player in [g.get("playerId")] + assists:
                    counts[player][key] += 1
        return counts

    def _box_players(self, box, side, special, owners, faceoffs=None, special_toi=None) -> list:
        """One side's box score: each skater's and goalie's counts and fantasy points. `faceoffs`:
        {nhl_id: [won, lost]} from the play-by-play (the box score has only the percentage);
        `special_toi`: {"pp": {nhl_id: seconds}, "sh": {...}} from the shift reports (compute_lines),
        empty before they are posted."""
        faceoffs = faceoffs if faceoffs is not None else defaultdict(lambda: [0, 0])
        special_toi = special_toi or {}
        team = box[side]["abbrev"]
        stats = box.get("playerByGameStats", {}).get(side, {})
        players = []
        for group in ("forwards", "defense"):
            for p in stats.get(group, []):
                counts = {"goals": p.get("goals", 0), "assists": p.get("assists", 0),
                          "points": p.get("points", 0), "shots": p.get("sog", 0),
                          "hits": p.get("hits", 0), "blocks": p.get("blockedShots", 0),
                          "pim": p.get("pim", 0), "plus_minus": p.get("plusMinus", 0),
                          "faceoff_wins": faceoffs[p["playerId"]][0], "faceoff_losses": faceoffs[p["playerId"]][1],
                          "ppp": special.get(p["playerId"], {}).get("ppp", 0),
                          "shp": special.get(p["playerId"], {}).get("shp", 0)}
                taken = sum(faceoffs[p["playerId"]])
                players.append({"id": p["playerId"], "name": p["name"]["default"], "team": team,
                                "number": p.get("sweaterNumber"), "position": p.get("position"),
                                "toi": p.get("toi"), "owner": owners.of(p["playerId"]),
                                "faceoff_pct": round(faceoffs[p["playerId"]][0] / taken, 3) if taken else None,
                                **{f"{k}_toi": clock(v.get(p["playerId"], 0)) for k, v in special_toi.items()},
                                "fantasy": self._points(counts, False), **counts})
        for p in stats.get("goalies", []):
            decision = p.get("decision")
            counts = {"saves": p.get("saves", 0), "goals_against": p.get("goalsAgainst", 0),
                      "shots_against": p.get("shotsAgainst", 0),
                      "wins": int(decision == "W"), "losses": int(decision == "L"),
                      "ot_losses": int(decision == "O"),
                      "shutouts": int(decision == "W" and p.get("goalsAgainst", 0) == 0)}
            # What a skater scores, a goalie scores too (the platforms score every player by
            # every rule): his goals and assists from the goals (his box line has none), his PIM.
            got = special.get(p["playerId"], {})
            extra = {"goals": got.get("goals", 0), "assists": got.get("assists", 0),
                     "points": got.get("goals", 0) + got.get("assists", 0),
                     "ppp": got.get("ppp", 0), "shp": got.get("shp", 0), "pim": p.get("pim", 0)}
            players.append({"id": p["playerId"], "name": p["name"]["default"], "team": team,
                            "number": p.get("sweaterNumber"), "position": "G", "toi": p.get("toi"),
                            "owner": owners.of(p["playerId"]), "decision": decision,
                            "fantasy": (round(self._points(counts, True) + self._points(extra, False), 2)
                                        if self.fantasy else None),
                            **counts, **extra})
        return players

    # ---------- games list and goal feed ----------

    def games(self, date: dt.date | None = None) -> dict:
        """Today's games, or `date`'s (the Games day picker)."""
        data = self.score_now() if date is None else self.feed(f"{API}/score/{date.isoformat()}").get()
        owners = self._owners()
        rows = []
        for g in data.get("games", []):
            away, home = g["awayTeam"], g["homeTeam"]
            teams = {away["abbrev"], home["abbrev"]}
            rows.append({
                "id": g["id"], "state": g["gameState"], "start_utc": g["startTimeUTC"],
                "away": {k: away.get(k) for k in ("abbrev", "score", "sog")},
                "home": {k: home.get(k) for k in ("abbrev", "score", "sog")},
                "period": (g.get("periodDescriptor") or {}).get("number"),
                "period_type": (g.get("periodDescriptor") or {}).get("periodType"),
                "clock": (g.get("clock") or {}).get("timeRemaining"),
                "running": bool((g.get("clock") or {}).get("running")),
                "intermission": bool((g.get("clock") or {}).get("inIntermission")),
                "situation": situation(g),
                "mine": owners.count("me", teams), "opp": owners.count("opp", teams),
            })
        return {"date": data.get("currentDate"), "team": owners.names["me"],
                "opponent": owners.names["opp"], "fantasy": self.fantasy, "games": rows}

    def _goal_rows(self, g: dict, owners, day: dt.date, totals: dict | None = None) -> list:
        """A score feed game's goals as the app shows them (the goal feed, a game's Summary): the
        scorer and assists, each with his owner and the fantasy points the goal earned him, the
        strength, and the score after it. `totals` ({"me", "opp"}) gathers the owners' points. The
        shootout's deciding goal is left out: it is no goal or assist in the stats, and worth nothing
        (the user, 2026-10-15); so is a goal whose scorer isn't named yet (the next copy has him)."""
        weights = self.scoreset.skaters if self.fantasy else {}
        away, home = g["awayTeam"]["abbrev"], g["homeTeam"]["abbrev"]
        rows = []
        for n, goal in enumerate(g.get("goals", [])):
            if not goal.get("playerId"):
                continue
            period = goal.get("periodDescriptor") or {}
            if period.get("periodType") == "SO":
                continue
            strength = goal.get("strength", "ev")
            bonus = weights.get({"pp": "ppp", "sh": "shp"}.get(strength, ""), 0)

            def person(player_id, name, to_date, base, photo=None):
                owner = owners.of(player_id)
                points = round(weights.get(base, 0) + bonus, 2) if owner else None
                if owner and totals is not None:
                    totals[owner] += points
                return {"id": player_id, "name": name, "to_date": to_date, "owner": owner,
                        "points": points,
                        "photo": photo or headshot(player_id, goal.get("teamAbbrev"), day)}

            rows.append({
                "game_id": g["id"], "n": n,
                "period": period.get("number"), "period_type": period.get("periodType"),
                "time": goal.get("timeInPeriod"), "team": goal.get("teamAbbrev"),
                "scorer": person(goal["playerId"], goal["name"]["default"], goal.get("goalsToDate"), "goals",
                                 goal.get("mugshot")),
                "assists": [person(a["playerId"], a["name"]["default"], a.get("assistsToDate"), "assists")
                            for a in goal.get("assists", [])],
                "strength": STRENGTHS.get(strength, strength.upper()),
                "modifier": None if goal.get("goalModifier") in (None, "none") else goal["goalModifier"],
                "score": f"{away} {goal.get('awayScore')}-{goal.get('homeScore')} {home}",
                "away_score": goal.get("awayScore"), "home_score": goal.get("homeScore"),
                "clip": goal.get("highlightClipSharingUrl"),
            })
        return rows

    def goals(self) -> dict:
        data, owners = self.score_now(), self._owners()
        day = dt.date.fromisoformat(data["currentDate"]) if data.get("currentDate") else dt.date.today()
        rows, totals = [], {"me": 0.0, "opp": 0.0}
        for g in data.get("games", []):
            for row in self._goal_rows(g, owners, day, totals):
                goal = g["goals"][row["n"]]
                scored, seen = self.store.clock.time_of(g, goal)
                # Seen arriving, or estimated; within one copy's arrivals, the estimate's order.
                row["order"] = (scored.timestamp(), estimated_time(g, goal).timestamp(), row["n"])
                row["at"], row["at_estimated"] = scored.isoformat(timespec="seconds"), not seen
                rows.append(row)
        # Newest first, by when each goal was scored (GoalClock); game clocks don't compare
        # across games.
        rows.sort(key=lambda r: r["order"], reverse=True)
        for r in rows:
            del r["order"]
        return {"team": owners.names["me"], "opponent": owners.names["opp"], "fantasy": self.fantasy,
                "totals": {k: round(v, 2) for k, v in totals.items()}, "goals": rows}

    def tonight(self) -> dict:
        """Every player you and your opponent hold, by plan player id: his team's game today (or
        None), and once it has started his box-score line with its fantasy points. `lineup_live`
        is your lineup's points so far (the plan's lineup as it stands; bench points don't count).
        Only the started games with someone held in them are fetched."""
        data, owners = self.score_now(), self._owners()
        on = self._players_on(data, owners.held, owners)
        players, live = {}, 0.0
        for h in owners.held:
            line = on[h["player_id"]]["line"]
            in_lineup = h["owner"] == "me" and h["player_id"] in owners.lineup
            if line and in_lineup:
                live += line["fantasy"]
            players[h["player_id"]] = {"owner": h["owner"], "in_lineup": in_lineup,
                                       "game": on[h["player_id"]]["game"], "line": line}
        return {"date": data.get("currentDate"), "team": owners.names["me"], "opponent": owners.names["opp"],
                "lineup_live": round(live, 2), "players": players}

    def day(self, date: dt.date, held: list) -> dict:
        """Another day's games (the Roster's day picker): for each of `held` ({player_id, nhl_id,
        team}), his team's game that day and, once it started, his box line -- tonight()'s players
        without the owners. `final`: every one of their games that day is over."""
        data = self.feed(f"{API}/score/{date.isoformat()}").get()
        players = self._players_on(data, held, self._owners())
        games = [p["game"] for p in players.values() if p["game"]]
        return {"date": date.isoformat(), "players": players,
                "final": all(g["state"] in FINAL_STATES for g in games)}

    def games_on(self, date: dt.date) -> int:
        """How many NHL games are on `date` (score/{date}): the Players filter's nights."""
        return len(self.feed(f"{API}/score/{date.isoformat()}").get().get("games", []))

    def slate(self, date: dt.date) -> dict:
        """{team: its game on `date`}, as day()'s: no box score is read."""
        return self._games_by_team(self.feed(f"{API}/score/{date.isoformat()}").get())

    @staticmethod
    def _games_by_team(data) -> dict:
        """{team: its game in a score feed, from its own side}."""
        games = {}
        for g in data.get("games", []):
            away, home = g["awayTeam"], g["homeTeam"]
            period = g.get("periodDescriptor") or {}
            base = {"id": g["id"], "state": g["gameState"], "start_utc": g["startTimeUTC"],
                    "period": period.get("number"), "period_type": period.get("periodType"),
                    "clock": (g.get("clock") or {}).get("timeRemaining"),
                    "intermission": bool((g.get("clock") or {}).get("inIntermission"))}
            games[away["abbrev"]] = {**base, "home": False, "vs": home["abbrev"],
                                     "score": away.get("score"), "vs_score": home.get("score")}
            games[home["abbrev"]] = {**base, "home": True, "vs": away["abbrev"],
                                     "score": home.get("score"), "vs_score": away.get("score")}
        return games

    def _players_on(self, data, held, owners) -> dict:
        """{player_id: {game, line}} for `held` ({player_id, nhl_id, team}) in a score feed's games:
        his team's game (or None) and, once it has started, his box-score line. Only the started
        games with one of them in it are fetched."""
        games, held_teams = self._games_by_team(data), {h["team"] for h in held}
        wanted = {h["nhl_id"] for h in held if h["nhl_id"] is not None}
        lines = {}
        for g in data.get("games", []):
            away, home = g["awayTeam"], g["homeTeam"]
            if g["gameState"] in LIVE_STATES | FINAL_STATES and {away["abbrev"], home["abbrev"]} & held_teams:
                box = self.game_feed(g["id"], "boxscore")
                special = self._special_points(g.get("goals", []))
                # Faceoffs only from the play-by-play: fetched only for a league that scores them.
                faceoffs = (self._faceoffs(self.game_feed(g["id"], "play-by-play"))
                            if self.fantasy and {"faceoff_wins", "faceoff_losses"} & set(self.scoreset.skaters)
                            else None)
                for side in ("awayTeam", "homeTeam"):
                    for p in self._box_players(box, side, special, owners, faceoffs):
                        if p["id"] in wanted:
                            lines[p["id"]] = p
        return {h["player_id"]: {"game": games.get(h["team"]),
                                 "line": lines.get(h["nhl_id"]) if h["nhl_id"] is not None else None}
                for h in held}

    # ---------- one game ----------

    def game(self, game_id: int, after: int = -1) -> dict:
        owners = self._owners()
        box = self.game_feed(game_id, "boxscore")
        summary = (self._score_game(game_id)
                   or (self._score_game(game_id, box["gameDate"]) if box.get("gameDate") else None) or {})
        rail = self.game_feed(game_id, "right-rail")
        pbp = self.game_feed(game_id, "play-by-play")
        special = self._special_points(summary.get("goals", []))
        faceoffs = self._faceoffs(pbp)
        special_toi = self._special_toi(game_id)
        sides = {side: {"abbrev": box[side]["abbrev"], "score": box[side].get("score"),
                        "sog": box[side].get("sog"),
                        "players": self._box_players(box, side, special, owners, faceoffs, special_toi)}
                 for side in ("awayTeam", "homeTeam")}
        names = {s["playerId"]: f"{s['firstName']['default'][:1]}. {s['lastName']['default']}"
                 for s in pbp.get("rosterSpots", [])}
        abbrev = {pbp["awayTeam"]["id"]: pbp["awayTeam"]["abbrev"], pbp["homeTeam"]["id"]: pbp["homeTeam"]["abbrev"]}
        # Each goal's strength, for its power-play / shorthanded points (the play-by-play has none).
        strengths = {((g.get("periodDescriptor") or {}).get("number"), g.get("timeInPeriod")): g.get("strength")
                     for g in summary.get("goals", [])}
        plays = [{**self._play(p, names, abbrev, owners), "fp": self._play_points(p, owners, strengths)}
                 for p in pbp.get("plays", [])]
        return {
            "id": game_id, "date": box.get("gameDate"), "state": box.get("gameState"),
            "period": (box.get("periodDescriptor") or {}).get("number"),
            "period_type": (box.get("periodDescriptor") or {}).get("periodType"),
            "clock": (box.get("clock") or {}).get("timeRemaining"),
            "running": bool((box.get("clock") or {}).get("running")),
            "intermission": bool((box.get("clock") or {}).get("inIntermission")),
            "situation": situation(box),
            "away": sides["awayTeam"], "home": sides["homeTeam"],
            "linescore": (rail.get("linescore") or {}).get("byPeriod", []),
            "shots_by_period": rail.get("shotsByPeriod", []),
            "team_stats": rail.get("teamGameStats", []),
            "goals": self._goal_rows(summary, owners, dt.date.fromisoformat(box["gameDate"]) if box.get("gameDate")
                                     else dt.date.today()) if summary else [],
            "plays": [p for p in reversed(plays) if p["sort"] > after],
            "last_sort": max((p["sort"] for p in plays), default=-1),
            "team": owners.names["me"], "opponent": owners.names["opp"], "fantasy": self.fantasy,
        }

    @staticmethod
    def _faceoffs(pbp) -> dict:
        """{nhl_id: [won, lost]} from the play-by-play's faceoffs."""
        faceoffs = defaultdict(lambda: [0, 0])
        for p in pbp.get("plays", []):
            if p.get("typeDescKey") == "faceoff":
                d = p.get("details") or {}
                if d.get("winningPlayerId"):
                    faceoffs[d["winningPlayerId"]][0] += 1
                if d.get("losingPlayerId"):
                    faceoffs[d["losingPlayerId"]][1] += 1
        return faceoffs

    def _special_toi(self, game_id) -> dict:
        """Each skater's power-play and shorthanded ice time from the Lines view (the box score has
        neither); {} before the shift reports are up, or if they cannot be read: the box shows
        without them."""
        try:
            teams = self.lines(game_id).get("teams", [])
        except Exception as error:  # noqa: BLE001 -- the box score stands without them
            print(f"special-teams TOI for {game_id} failed: {type(error).__name__}: {error}", file=sys.stderr)
            return {}
        if not teams:
            return {}
        return {k: {p: s for t in teams for p, s in t[f"{k}_toi"].items()} for k in ("pp", "sh")}

    def _play_points(self, p, owners, strengths) -> dict:
        """The fantasy points a play earned each owner -- {"me": 4.0} -- in the league's scoring: the
        scorer's goal (and shot), the assists, a power-play or shorthanded point from the goal's
        strength, a shot, hit, block or penalty minutes, and the goalie's save or goal against.
        A goalie's win, loss and shutout come with the decision, in the box score, not here."""
        d, kind = p.get("details") or {}, p.get("typeDescKey", "")
        if not self.fantasy:
            return {}
        sk, gk = self.scoreset.skaters, self.scoreset.goalies
        credit = []
        if (p.get("periodDescriptor") or {}).get("periodType") == "SO":
            pass                    # shootout attempts: no goals, shots, saves or goals against
        elif kind == "goal":
            period = (p.get("periodDescriptor") or {}).get("number")
            bonus = sk.get({"pp": "ppp", "sh": "shp"}.get(strengths.get((period, p.get("timeInPeriod"))), ""), 0)
            credit += [(d.get("scoringPlayerId"), sk.get("goals", 0) + sk.get("shots", 0) + bonus),
                       (d.get("assist1PlayerId"), sk.get("assists", 0) + bonus),
                       (d.get("assist2PlayerId"), sk.get("assists", 0) + bonus),
                       (d.get("goalieInNetId"), gk.get("goals_against", 0))]
        elif kind == "shot-on-goal":
            credit += [(d.get("shootingPlayerId"), sk.get("shots", 0)), (d.get("goalieInNetId"), gk.get("saves", 0))]
        elif kind == "hit":
            credit.append((d.get("hittingPlayerId"), sk.get("hits", 0)))
        elif kind == "blocked-shot" and d.get("reason") != "teammate-blocked":   # a teammate's shot: no block
            credit.append((d.get("blockingPlayerId"), sk.get("blocks", 0)))
        elif kind == "penalty":
            credit.append((d.get("committedByPlayerId"), sk.get("pim", 0) * (d.get("duration") or 0)))
        out = defaultdict(float)
        for player, points in credit:
            owner = owners.of(player) if player else None
            if owner and points:
                out[owner] += points
        return {owner: round(points, 2) for owner, points in out.items()}

    @staticmethod
    def _play(p, names, abbrev, owners) -> dict:
        """A play as a sentence: `text`, and `parts`, the same with each player as [id, name]."""
        d, kind = p.get("details") or {}, p.get("typeDescKey", "")
        # A name goes into the sentence between marks no name holds, to be found again in `parts`.
        who = lambda key: f"\x00{d[key]}\x01{names[d[key]]}\x00" if names.get(d.get(key)) else ""
        if kind == "goal":
            helpers = ", ".join(n for n in (who("assist1PlayerId"), who("assist2PlayerId")) if n)
            text = f"{who('scoringPlayerId')}" + (f" ({helpers})" if helpers else " (unassisted)")
        elif kind in ("shot-on-goal", "missed-shot"):
            text = who("shootingPlayerId") + (f", {d['shotType']}" if d.get("shotType") else "")
            # On net (a shot on goal, which scores) or missed, and where (only shots on goal count).
            if kind == "shot-on-goal":
                text += " · on net" + (f", saved by {who('goalieInNetId')}" if who("goalieInNetId") else "")
            else:
                text += " · missed" + (f": {d['reason'].replace('-', ' ')}" if d.get("reason") else "")
        elif kind == "blocked-shot":
            text = f"{who('blockingPlayerId')} blocks {who('shootingPlayerId')}"
        elif kind == "hit":
            text = f"{who('hittingPlayerId')} on {who('hitteePlayerId')}"
        elif kind == "faceoff":
            text = f"{who('winningPlayerId')} beats {who('losingPlayerId')}"
        elif kind == "penalty":
            text = (f"{who('committedByPlayerId') or 'bench'}: {d.get('descKey', '').replace('-', ' ')}, "
                    f"{d.get('duration', '')} min")
        elif kind in ("giveaway", "takeaway"):
            text = who("playerId")
        elif kind == "stoppage":
            text = (d.get("reason") or "").replace("-", " ")
        else:
            text = ""
        involved = [d[k] for k in ("scoringPlayerId", "assist1PlayerId", "assist2PlayerId", "shootingPlayerId",
                                   "blockingPlayerId", "hittingPlayerId", "hitteePlayerId", "winningPlayerId",
                                   "losingPlayerId", "committedByPlayerId", "playerId") if d.get(k)]
        marks = sorted({o for o in (owners.of(i) for i in involved) if o})
        period = p.get("periodDescriptor") or {}
        parts = [piece if i % 2 == 0 else [int(piece.split("\x01")[0]), piece.split("\x01")[1]]
                 for i, piece in enumerate(text.split("\x00")) if piece]
        text = "".join(piece if isinstance(piece, str) else piece[1] for piece in parts)
        return {"sort": p.get("sortOrder", 0), "period": period.get("number"),
                "period_type": period.get("periodType"), "time": p.get("timeInPeriod"), "type": kind,
                "team": abbrev.get(d.get("eventOwnerTeamId"), ""), "text": text, "parts": parts, "owners": marks}

    # ---------- lines ----------

    def lines(self, game_id: int) -> dict:
        pbp_feed = self.feed(f"{API}/gamecenter/{game_id}/play-by-play")
        pbp = self.game_feed(game_id, "play-by-play")
        if pbp.get("gameState") not in LIVE_STATES | FINAL_STATES:
            return {"id": game_id, "state": pbp.get("gameState"), "teams": [],
                    "note": "the game has not started"}
        reports = [self.feed(html_shift_report.report_url(game_id, home), html=True) for home in (False, True)]
        bodies = []
        for report in reports:
            try:
                bodies.append(report.get())
            except requests.HTTPError as error:     # not posted yet, early in a game
                return {"id": game_id, "state": pbp.get("gameState"), "teams": [],
                        "note": f"time-on-ice report not available yet ({error.response.status_code})"}
        if pbp.get("gameState") in FINAL_STATES:
            for report in reports:
                report.final = True
        versions = (pbp_feed.version, *(r.version for r in reports))
        cached = self.lines_cache.get(game_id)
        owners = self._owners()
        if cached and cached[0] == versions and cached[2] == owners.key:
            return cached[1]
        result = compute_lines(game_id, pbp, bodies, owners)
        result["reports_modified"] = [r.modified for r in reports]
        self.lines_cache[game_id] = (versions, result, owners.key)
        return result


def compute_lines(game_id, pbp, report_bodies, owners) -> dict:
    """Both teams' units from the TOI reports (away, home) and the play-by-play."""
    away_id, home_id = pbp["awayTeam"]["id"], pbp["homeTeam"]["id"]
    abbrev = {away_id: pbp["awayTeam"]["abbrev"], home_id: pbp["homeTeam"]["abbrev"]}
    spots = pbp.get("rosterSpots", [])
    by_sweater = {(s["teamId"], int(s["sweaterNumber"])): s["playerId"] for s in spots if s.get("sweaterNumber") is not None}
    position = {s["playerId"]: s.get("positionCode") for s in spots}
    names = {s["playerId"]: f"{s['firstName']['default'][:1]}. {s['lastName']['default']}" for s in spots}

    shifts = []
    for team_id, body in ((away_id, report_bodies[0]), (home_id, report_bodies[1])):
        for row in html_shift_report.parse_report(body):
            player = by_sweater.get((team_id, row["sweater_number"]))
            if player is not None and row["period"] != lineup_calc.SHOOTOUT_PERIOD:
                start = (row["period"] - 1) * PERIOD_S
                shifts.append((team_id, player, start + row["start_seconds"], start + row["end_seconds"]))
    total = max((end for *_, end in shifts), default=0)
    if total == 0:
        return {"id": game_id, "state": pbp.get("gameState"), "teams": [], "note": "no shifts reported yet"}

    on_ice = {t: [set() for _ in range(total)] for t in (away_id, home_id)}
    for team_id, player, start, end in shifts:
        for sec in range(start, min(end, total)):
            on_ice[team_id][sec].add(player)

    # Strength each second from who the reports put on the ice, not from the play-by-play's
    # situation codes: live, those lag and misreport (2026-10-02, BOS-WPG: a power play coded as
    # both goalies pulled, and a power-play code back after the penalty had expired). A line-change
    # overlap can show a sixth skater for a moment, so 5v5 asks for at least five a side with both
    # goalies in, and a power play for an opponent with its goalie in and four or fewer skaters.
    # A goalie's shift is written only when it ends (usually at the period's end), so after the
    # last written one he is taken to be in net; before it, a gap is a pulled goalie.
    def counts(team):
        written = max((end for t, p, _, end in shifts if t == team and position.get(p) == "G"), default=0)
        skaters, goalie = [0] * total, [sec >= written for sec in range(total)]
        for sec, players in enumerate(on_ice[team]):
            for p in players:
                if position.get(p) == "G":
                    goalie[sec] = True
                else:
                    skaters[sec] += 1
        return skaters, goalie

    skaters, goalie = {}, {}
    for team in (away_id, home_id):
        skaters[team], goalie[team] = counts(team)
    # The reports are rewritten during the game and can stop short of their longest shift: on
    # 2026-10-02 (BOS-WPG) a few shifts ran to 19:59 of the 2nd while nobody was on the ice after
    # 16:05. The game so far ends at the last second both teams have skaters on the ice.
    covered = max((sec for sec in range(total) if skaters[away_id][sec] >= 3 and skaters[home_id][sec] >= 3),
                  default=-1) + 1
    if covered == 0:
        return {"id": game_id, "state": pbp.get("gameState"), "teams": [], "note": "no shifts reported yet"}
    total = covered
    for team in (away_id, home_id):
        on_ice[team], skaters[team], goalie[team] = on_ice[team][:total], skaters[team][:total], goalie[team][:total]
    # Play the reports leave out before that (2026-10-02, BOS-WPG: 16:05-19:21 of the 2nd, for
    # everyone): counted as no strength at all, and said so.
    missing = sum(1 for sec in range(total) if skaters[away_id][sec] < 3 or skaters[home_id][sec] < 3)
    strength = {"5v5": [goalie[away_id][s] and goalie[home_id][s] and skaters[away_id][s] >= 5
                        and skaters[home_id][s] >= 5 for s in range(total)],
                "pp": {team: [goalie[other][s] and skaters[other][s] <= 4 and skaters[team][s] > skaters[other][s]
                              for s in range(total)]
                       for team, other in ((away_id, home_id), (home_id, away_id))}}
    ev = [sec for sec in range(total) if strength["5v5"][sec]]
    windows = {"recent": ev[-RECENT_5V5_S:], "game": ev}
    last = total - 1
    as_of = f"P{last // PERIOD_S + 1} {clock(last % PERIOD_S)}"

    def player(p, toi):
        return {"id": p, "name": names.get(p, str(p)), "position": position.get(p), "toi": toi.get(p, 0),
                "owner": owners.of(p)}

    def units(team, seconds, eligible, size, limit):
        pair, toi = lineup_calc._shared_seconds(on_ice[team], seconds, eligible)
        clusters = [u for u in lineup_calc._cluster(pair, toi, size) if len(u) >= 2][:limit]
        out = []
        for rank, unit in enumerate(clusters, 1):
            together = sum(1 for sec in seconds if unit <= on_ice[team][sec])
            members = sorted(unit, key=lambda p: (position.get(p) not in ("C",), position.get(p) == "D", -toi.get(p, 0)))
            out.append({"rank": rank, "shared": together, "thin": together < MIN_UNIT_S,
                        "players": [player(p, toi) for p in members]})
        return out

    teams = []
    for team in (away_id, home_id):
        other = home_id if team == away_id else away_id
        dressed = {p for secs in on_ice[team] for p in secs}
        forwards = {p for p in dressed if position.get(p) in FORWARDS}
        defence = {p for p in dressed if position.get(p) == "D"}
        skaters = forwards | defence
        entry = {"team": abbrev[team], "windows": {}}
        for name, seconds in windows.items():
            entry["windows"][name] = {
                "seconds": len(seconds),
                "forwards": units(team, seconds, forwards, 3, lineup_calc.MAX_FORWARD_LINES),
                "defence": units(team, seconds, defence, 2, lineup_calc.MAX_DEFENSE_PAIRS),
            }
        pp = [sec for sec in range(total) if strength["pp"][team][sec]]
        sh = [sec for sec in range(total) if strength["pp"][other][sec]]
        entry["pp_seconds"], entry["sh_seconds"] = len(pp), len(sh)
        # Each skater's own seconds on the ice in those (the box score's PP / SH TOI).
        entry["pp_toi"] = dict(Counter(p for sec in pp for p in on_ice[team][sec] if p in skaters))
        entry["sh_toi"] = dict(Counter(p for sec in sh for p in on_ice[team][sec] if p in skaters))
        entry["pp"] = units(team, pp, skaters, 5, lineup_calc.MAX_SPECIAL_TEAMS_UNITS) if len(pp) >= MIN_UNIT_S else []
        entry["pk"] = units(team, sh, skaters, 4, lineup_calc.MAX_SPECIAL_TEAMS_UNITS) if len(sh) >= MIN_UNIT_S else []
        teams.append(entry)
    return {"id": game_id, "state": pbp.get("gameState"), "as_of": as_of, "missing_seconds": missing,
            "teams": teams}
