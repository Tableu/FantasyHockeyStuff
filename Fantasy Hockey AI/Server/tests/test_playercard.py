"""The player page's answer (playercard.py, GET /player/{id}), offline: a database that answers from
the rows here and the nightly's files written to a temporary folder."""

import datetime as dt
import json

import pandas as pd
import pyodbc
import pytest

import paths
import playercard

TODAY = dt.date(2026, 12, 25)               # a Friday; its Monday-to-Sunday week starts on the 21st
FORWARD, DEFENSEMAN, GOALIE = 1, 2, 3
NAMES = {FORWARD: ("Traded Forward", "C"), DEFENSEMAN: ("Steady Defender", "D"), GOALIE: ("Main Goalie", "G")}
SKATERS = {"goals": 4.0, "assists": 2.5, "ppp": 1.0, "shp": 1.25, "shots": 0.25, "pim": 0.2, "hits": 0.4, "blocks": 0.4}
GOALIES = {"wins": 3.0, "losses": -1.5, "ot_losses": 1.0, "shutouts": 2.5, "saves": 0.25, "goals_against": -1.0}


class Scores:
    skaters, goalies = SKATERS, GOALIES


def game(date, team=10, opp=20, **line):
    base = dict.fromkeys(["goals", "assists", "plus_minus", "ppg", "ppp", "shg", "shp", "shots", "hits", "blocks", "pim",
                          "fow", "fol", "takeaways", "giveaways", "pp_toi", "sh_toi"], 0)
    return {"game_id": int(date.replace("-", "")), "date": dt.date.fromisoformat(date), "team_id": team, "opp_id": opp, "home": 1, "us": 3, "them": 2,
            "last_period": "REG", **base, "toi": 1200, "line": 1, "pair": None, "pp_unit": 1, **line}


LOGS = {(FORWARD, 2026): [game("2026-10-05", goals=1, shots=4, fow=6, fol=4), game("2026-12-22", team=20, opp=10, assists=2, us=1, them=2,
                                                                                 last_period="OT")],
        (DEFENSEMAN, 2026): [game("2026-12-20", blocks=5)], (DEFENSEMAN, 2025): [game("2026-01-10", goals=1)]}


def total(year, teams, **line):
    base = dict.fromkeys(["goals", "assists", "ppg", "ppp", "shg", "shp", "shots", "hits", "blocks", "pim"], 0)
    return {"year": year, "teams": teams, "gp": 70, **base, "toi_pg": 1100.0, **line}


TOTALS = {FORWARD: [total(2024, "DET, MTL", goals=20), total(2019, "DET", goals=10), total(2003, "DET", goals=5, hits=None)],
          GOALIE: [{"year": 2025, "teams": "TBL", "gp": 58, "starts": 58, "wins": 39, "losses": 15, "ot_losses": 4,
                    "shutouts": 2, "shots_against": 1483, "saves": 1353, "goals_against": 132, "toi": 205845}]}
DETAILS = {FORWARD: [{"year": 2024, "gp": 70, "fow": 60, "fol": 40, "takeaways": 9, "giveaways": 8}]}
TEAM = {FORWARD: 20, DEFENSEMAN: 10, GOALIE: 10}
NIGHTS = ["2026-12-21", "2026-12-22", "2026-12-25", "2026-12-26", "2026-12-28", "2027-01-05"]


class Cursor:
    def execute(self, sql, params=()):
        pid = params[0] if params else None
        if "WHERE NHLPlayerID" in sql:
            pid -= 8470000
        if "FROM Reference.Players" in sql:
            rows = [{"player_id": pid, "nhl_id": 8470000 + pid, "name": NAMES[pid][0], "position": NAMES[pid][1], "shoots": "L",
                     "birth_date": dt.date(1996, 7, 30), "height_in": 73.0, "weight_lb": 198.0}] if pid in NAMES else []
        elif "Abbreviation AS abbrev" in sql:
            rows = [{"id": 10, "abbrev": "DET"}, {"id": 20, "abbrev": "MTL"}]
        elif "Stats.PlayerGameStats" in sql:
            rows = [dict(r) for r in LOGS.get((pid, params[1]), [])] or None
        elif "Stats.SeasonTotals" in sql:
            rows = TOTALS.get(pid)
        elif "Stats.PlayerSeasonStats" in sql:
            rows = DETAILS.get(pid)
        elif "MAX(GameDate)" in sql:
            rows = [{"day": dt.date(2026, 12, 23)}]
        elif "PlayerTeamHistory" in sql:
            rows = [{"id": TEAM[pid]}]
        elif "Reference.Schedule" in sql:
            rows = [{"date": dt.date.fromisoformat(d), "start_utc": dt.datetime(2026, 12, 27, 0, 0), "home_id": pid,
                     "away_id": 30 - pid} for d in NIGHTS]
        else:
            raise AssertionError(sql)
        rows = rows or []
        self.description = [(k,) for k in (rows[0] if rows else {"none": 0})]
        self.rows = [tuple(r.values()) for r in rows]

    def fetchall(self):
        return self.rows


class Connection:
    opened = 0

    def __init__(self):
        type(self).opened += 1

    def cursor(self):
        return Cursor()

    def close(self):
        pass


@pytest.fixture
def cards(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "FEATURES_DIR", tmp_path)
    advanced = {"player_id": [FORWARD, FORWARD], "season": ["2025-26", "2026-27"], "group": "F", "gp": [70, 2],
                "ixg_pg": [0.3, 0.5], "ixg_pg_pct": [60.0, float("nan")], "x_goals": [20.0, 1.0], "x_assists": [20.0, 2.0],
                "x_ppp": [10.0, 1.0], "shp": 0.0, "shots": [100.0, 4.0], "pim": 0.0, "hits": 0.0, "blocks": 0.0}
    pd.DataFrame(advanced).to_parquet(tmp_path / "player_advanced_skaters.parquet")
    pd.DataFrame({"player_id": [GOALIE], "season": ["2026-27"], "gp": [2], "starts": [1], "sv_pct": [92.0],
                  "sv_pct_pct": [66.4], "xga_scale": [2.0]}).to_parquet(tmp_path / "player_advanced_goalies.parquet")
    pd.DataFrame({"player_id": [GOALIE], "game_id": [5], "xga": [1.5]}).to_parquet(
        tmp_path / "advanced_goalies_2026-27.parquet")
    starts = {"game_id": 5, "game_date": pd.Timestamp("2026-12-22"), "team_id": 10, "player_id": GOALIE, "opp_team_id": 20,
              "is_home": False, "team_score": 1, "opp_score": 0, "last_period_type": "REG", "is_starter": True,
              "toi_seconds": 3600, "shots_against": 30, "saves": 30, "goals_against": 0, "appeared": True, "wins": 1,
              "losses": 0, "ot_losses": 0, "shutouts": 1}
    pd.DataFrame([starts, {**starts, "game_id": 6, "game_date": pd.Timestamp("2026-12-23"), "appeared": False}]
                 ).to_parquet(tmp_path / "goalie_starts_2026-27.parquet")
    pd.DataFrame({"player_id": [FORWARD], "gp": [70], "pp_toi": [7000.0], "sh_toi": [700.0]}).to_parquet(
        tmp_path / "advanced_skaters_2024-25.parquet")
    pd.DataFrame({"player_id": [FORWARD], "game_id": [20261005], "pp_toi": [90.0], "sh_toi": [30.0]}).to_parquet(
        tmp_path / "strength_toi_2026-27.parquet")
    page = {"league": "NHL", "game_type": 2, "player_id": FORWARD}
    pd.DataFrame([{**page, "season": "2024-25", "plus_minus": 5.0, "faceoff_pct": 0.6},
                  {**page, "season": "2024-25", "plus_minus": -2.0, "faceoff_pct": 0.4},
                  {**page, "season": "2019-20", "plus_minus": -21.0, "faceoff_pct": 0.5242},
                  {**page, "season": "2019-20", "league": "AHL", "plus_minus": 9.0, "faceoff_pct": 0.1}]
                 ).to_parquet(tmp_path / "player_careers.parquet")
    return playercard.Cards(connect=Connection)


def row(player_id, **over):
    return {"player_id": player_id, "positions": "C", "status": None, "rate": 3.0, "ros_points": 120.0, "per_game": 2.5,
            "plays_tonight": 1.0, "on_ir": False, "on_waivers": False, **over}


def plan(**over):
    return {"game_date": "2026-12-25", "generated_at": "x", "team": "Mine", "opponent": "Theirs", "roster": [],
            "opponent_roster": [], "free_agents": [], "other_rosters": [], "goalie_line": 4.0, "goalie_starts": {}, **over}


def card(cards, player_id, p=None, scores=Scores):
    out = cards.view(cards.facts(player_id, TODAY), TODAY, "MON", scores, p)
    json.dumps(out, allow_nan=False)            # what the server sends: no NaN, no dates
    return out


def rows(t):
    return [dict(zip(t["columns"], r)) for r in t["rows"]]


def test_traded_forward(cards):
    out = card(cards, FORWARD, plan(other_rosters=[{"team": "Third", "players": [row(FORWARD)]}]))
    assert out["player"]["team"] == "MTL" and out["player"]["group"] == "F"
    log = rows(out["log"]["2026-27"])
    assert [(r["date"], r["team"], r["opp"], r["result"], r["fp"]) for r in log] == [
        ("2026-12-22", "MTL", "DET", "OTL", 5.0), ("2026-10-05", "DET", "MTL", "W", 5.0)]
    assert out["season"]["fp"] == 10 and out["season"]["fp_per_game"] == 5 and out["season"]["fo_pct"] == 60
    assert out["season"]["xfp_per_game"] == 5.5             # (4x1 + 2.5x2 + 1 + .25x4) / 2 games
    career = {r["season"]: r for r in rows(out["career"])}
    assert career["2026-27"]["teams"] == "DET/MTL"
    # Traded: a row per team on the NHL's page. +/- adds up; the faceoff % is our own counts'.
    assert (career["2024-25"]["plus_minus"], career["2024-25"]["fo_pct"], career["2024-25"]["pp_toi_pg"]) == (3, 60, 100)
    assert (career["2019-20"]["plus_minus"], career["2019-20"]["fo_pct"]) == (-21, 52.42)
    assert career["2019-20"]["takeaways"] is None
    assert career["2003-04"]["fp"] is None                  # hits are scored here and not known then
    assert out["fantasy"]["owner"] == {"team": "Third", "mine": False, "opponent": False}
    assert out["advanced"]["stats"] == ["ixg_pg"] and out["advanced"]["percentiles"] == {"ixg_pg": None}
    assert [r["season"] for r in rows(out["advanced"]["seasons"])] == ["2026-27", "2025-26"]


def test_week_of_a_skater(cards):
    this, coming = card(cards, FORWARD, plan(free_agents=[row(FORWARD)]))["weeks"]
    assert (this["from"], this["to"], coming["to"]) == ("2026-12-21", "2026-12-27", "2027-01-03")
    games = {g["date"]: g for g in this["games"]}
    assert games["2026-12-21"]["played"] is False           # his team played, he did not
    assert games["2026-12-22"]["fp"] == 5.0
    assert (games["2026-12-25"]["projected"], games["2026-12-26"]["projected"]) == (2.5, 3.0)   # tonight, later
    assert this["total"] == 10.5 and coming["total"] == 3.0


def test_defenseman_hurt_until_next_week(cards):
    hurt = row(DEFENSEMAN, per_game=0.0, status="OUT", back="2026-12-28")
    out = card(cards, DEFENSEMAN, plan(roster=[hurt]))
    assert out["player"]["group"] == "D" and out["fantasy"]["owner"]["mine"] is True
    this, coming = out["weeks"]
    assert all(g["out"] and g["projected"] == 0 for g in this["games"] if g["date"] >= "2026-12-25")
    assert coming["games"][0]["projected"] == 3.0           # back: his rate, not the hurt night's 0
    assert rows(out["log"]["2025-26"])[0]["fp"] == 4.0
    assert out["advanced"]["percentiles"] is None           # no advanced stats of his yet


def test_later_nights_are_the_longer_term_rate():
    word = playercard.coming(plan(), row(FORWARD), False)          # 2.5 tonight, 3.0 longer-term
    assert playercard.night_projection(word, "2026-12-25", False)["projected"] == 2.5
    assert playercard.night_projection(word, "2026-12-27", False)["projected"] == 3.0


def test_goalie(cards):
    starts = {str(GOALIE): {"2026-12-26": 0.7, "2026-12-28": 0.25}}
    out = card(cards, GOALIE, plan(opponent_roster=[row(GOALIE, positions="G", plays_tonight=0.9)], goalie_starts=starts))
    assert out["goalie"] and out["fantasy"]["owner"] == {"team": "Theirs", "mine": False, "opponent": True}
    (only,) = rows(out["log"]["2026-27"])                   # the night he only dressed is not a game
    assert (only["shutouts"], only["xga"], only["gsax"], only["fp"], only["opp"]) == (1, 3, 3, 13, "MTL")
    assert out["season"]["fp"] == 13 and out["season"]["xfp_per_game"] is None
    games = {g["date"]: g for w in out["weeks"] for g in w["games"]}
    assert (games["2026-12-25"]["projected"], games["2026-12-25"]["start"]) == (3.6, 0.9)
    assert (games["2026-12-26"]["projected"], games["2026-12-28"]["projected"]) == (2.8, 1.0)
    assert "projected" not in games.get("2027-01-05", {})
    assert out["advanced"]["percentiles"] == {"sv_pct": 66}
    assert rows(out["career"])[1]["fp"] == pytest.approx(39 * 3 - 15 * 1.5 + 4 + 5 + 1353 * .25 - 132)


def test_power_play_time_is_the_on_ice_stats(cards):
    LOGS[(FORWARD, 2026)][1]["pp_toi"] = 200                # not in the file yet: the box score's
    try:
        out = card(cards, FORWARD)
    finally:
        LOGS[(FORWARD, 2026)][1]["pp_toi"] = 0
    assert [(r["pp_toi"], r["sh_toi"]) for r in rows(out["log"]["2026-27"])] == [(200, 0), (90, 30)]
    assert (out["season"]["pp_toi_pg"], out["season"]["sh_toi_pg"]) == (145, 15)


def test_nhl_id_finds_the_same_player(cards):
    assert card(cards, 8470000 + FORWARD)["player"] == card(cards, FORWARD)["player"]
    assert card(cards, 8470000 + FORWARD)["log"] == card(cards, FORWARD)["log"]


def test_percentiles_say_who_they_are_among(cards):
    assert card(cards, GOALIE)["advanced"]["peers"] == {"count": 1, "medians": {"sv_pct": 92}}
    assert card(cards, FORWARD)["today"] == TODAY.isoformat()


def test_last_ten(cards, tmp_path):
    assert card(cards, FORWARD)["advanced"]["last10"] is None           # before the nightly that adds the file
    cards.kept.clear()
    pd.DataFrame({"player_id": [FORWARD, DEFENSEMAN], "season": "2026-27", "group": ["F", "D"], "gp": [10, 10],
                  "ixg_pg": [0.8, 0.1], "ixg_pg_pct": [81.2, 5.0], "first_date": [dt.date(2026, 12, 1)] * 2,
                  "last_date": [dt.date(2026, 12, 23)] * 2}).to_parquet(tmp_path / "player_last10_skaters.parquet")
    assert card(cards, FORWARD)["advanced"]["last10"] == {
        "values": {"ixg_pg": 0.8}, "percentiles": {"ixg_pg": 81}, "usual": {}, "peers": {"count": 1, "medians": {"ixg_pg": 0.8}},
        "games": 10, "from": "2026-12-01", "to": "2026-12-23"}


def test_last_night_not_loaded_yet(cards):
    facts = cards.facts(DEFENSEMAN, TODAY)
    facts = {**facts, "games": [{"date": "2026-12-24", "start_utc": None, "opp": "MTL", "home": True}]}
    assert cards.view(facts, TODAY, "MON", Scores, plan())["weeks"][0]["games"][0]["played"] is None


def test_injury_status_needs_no_league(cards, tmp_path):
    assert card(cards, FORWARD, scores=None)["player"]["status"] is None        # no report file yet
    report = lambda *rows: pd.DataFrame(rows, columns=["player_id", "status", "gtd"]).to_parquet(
        tmp_path / "injury_status.parquet")
    report((FORWARD, "OUT", False), (DEFENSEMAN, "ACTIVE", True), (GOALIE, "ACTIVE", False))
    assert [card(cards, p, scores=None)["player"]["status"] for p in (FORWARD, DEFENSEMAN, GOALIE)] == ["OUT", "GTD", None]
    # In a league it is still the report's, not an older plan's.
    assert card(cards, GOALIE, plan(roster=[row(GOALIE, status="OUT")]))["player"]["status"] is None


def test_without_a_league(cards):
    out = card(cards, FORWARD, scores=None)
    assert out["fantasy"] is None and out["scoring"] is None and "fp" not in out["season"]
    assert "fp" not in out["log"]["2026-27"]["columns"] and "fp" not in out["career"]["columns"]
    assert out["weeks"][0]["total"] is None


def test_plan_saved_before_it_had_every_roster(cards):
    old = plan()
    for key in ("other_rosters", "goalie_line", "goalie_starts"):
        del old[key]
    assert card(cards, FORWARD, old)["fantasy"]["owner"] is None
    old["free_agents"] = [row(GOALIE)]
    assert "projected" not in card(cards, GOALIE, old)["weeks"][0]["games"][-1]


def test_read_once_and_unknown_players_not_kept(cards):
    before = Connection.opened
    cards.facts(FORWARD, TODAY), cards.facts(FORWARD, TODAY)
    assert Connection.opened == before + 1
    assert cards.facts(999, TODAY) is None and len(cards.kept) == 1


def test_endpoint(cards, server_app, added_league, make_user, monkeypatch):
    _, call, _ = server_app
    stubbed = cards.facts
    monkeypatch.setattr(playercard.Cards, "facts", lambda self, player_id, today: stubbed(player_id, TODAY))
    got = call("GET", f"/player/{FORWARD}")
    assert got.status_code == 200 and got.json()["league"] is None and got.json()["fantasy"] is None
    assert got.json()["player"]["photo"].endswith("/MTL/8470001.png")
    _, cookie = make_user(added_league.name)
    mine = call("GET", f"/player/{FORWARD}", cookie).json()             # a league with no plan yet
    assert mine["league"] == added_league.name and mine["season"]["fp"] == 10 and mine["fantasy"] is None
    assert call("GET", "/player/999").status_code == 404
    assert call("GET", f"/player/{FORWARD}?league={added_league.name}").status_code == 404


def test_database_down_is_a_503(server_app, monkeypatch):
    def refuse():
        raise pyodbc.OperationalError("08001", "no server")
    _, call, _ = server_app
    monkeypatch.setattr(playercard.Cards, "facts", playercard.Cards(connect=refuse).facts)
    got = call("GET", "/player/1")
    assert got.status_code == 503 and "08001" not in got.text


def test_plan_carries_each_goalies_starts():
    import types
    import live
    engine = types.SimpleNamespace(goalie_line_mean=4.0)
    view = types.SimpleNamespace(goalie_nights={(3, pd.Timestamp("2026-12-26")): (3.0, 1.0),
                                                (3, pd.Timestamp("2026-12-28")): (1.0, 1.0)})
    name = next(c for c in vars(live).values() if isinstance(c, type) and hasattr(c, "_goalie_starts"))
    assert name._goalie_starts(engine, view) == {"3": {"2026-12-26": 0.75, "2026-12-28": 0.25}}
