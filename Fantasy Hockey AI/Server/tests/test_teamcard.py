"""The team page's answer (teamcard.py, GET /team/{abbreviation}), offline: a database that answers from
the rows here and the nightly's files written to a temporary folder."""

import datetime as dt
import json

import pandas as pd
import pyodbc
import pytest

import paths
import playercard
import teamcard

TODAY = dt.date(2026, 12, 25)               # a Friday; its Monday-to-Sunday week starts on the 21st
OLD_UTA, UTA, DET, MTL = 65, 18, 11, 20
TEAMS = {OLD_UTA: "UTA", UTA: "UTA", DET: "DET", MTL: "MTL"}
CENTER, WING, DEFENSE, GOALIE, HURT, CALLUP, MOVED, IDLE = range(1, 9)
NAMES = {CENTER: ("Cee Center", "C"), WING: ("Lou Wing", "L"), DEFENSE: ("Dee Fense", "D"), GOALIE: ("Main Goalie", "G"),
         HURT: ("Hurt Goalie", "G"), CALLUP: ("Call Up", "R"), MOVED: ("Moved On", "D"), IDLE: ("Never Played", "D")}
GAMES = [("2026-12-20", UTA, MTL, 3, 1), ("2026-12-22", MTL, UTA, 4, 2)]        # home, away and their goals
SKATER = {"goals": 1.0, "assists": 0.0, "plus_minus": 1.0, "ppg": 0.0, "ppp": 0.0, "shg": 0.0, "shp": 0.0, "shots": 4.0, "hits": 0.0,
          "blocks": 0.0, "pim": 0.0, "fow": 0.0, "fol": 0.0, "takeaways": 0.0, "giveaways": 0.0}


class Scores:
    skaters, goalies = {"goals": 4.0, "shots": 0.25}, {"wins": 3.0, "goals_against": -1.0}


class Cursor:
    def execute(self, sql, params=()):
        person = lambda i, **more: {"id": i, "name": NAMES[i][0], "position": NAMES[i][1], **more}
        if "FROM Reference.Teams" in sql:
            rows = [{"id": i, "abbrev": a} for i, a in TEAMS.items()]
        elif "Reference.Schedule" in sql:
            nights = [(d, h, a) for d, h, a, *_ in GAMES] + [("2026-12-26", UTA, MTL), ("2026-12-29", DET, UTA)]
            rows = [{"date": dt.date.fromisoformat(d), "start_utc": dt.datetime(2026, 12, 27), "home_id": h, "away_id": a} for d, h, a in nights]
        elif "SELECT TOP 1 g.GameID" in sql:
            rows = [{"game_id": 2, "date": dt.date(2026, 12, 22), "home_id": MTL, "away_id": UTA}]
        elif "h.TeamID <> ?" in sql:
            rows = [{"id": MOVED}]
        elif "l.ForwardLine AS line" in sql:
            unit = {"line": None, "pair": None, "pp_unit": None, "pp_seconds": 0, "pk_unit": None, "sh_seconds": 0}
            rows = [person(CENTER, **{**unit, "line": 1, "pp_unit": 1, "pp_seconds": 90}), person(WING, **{**unit, "line": 1, "pp_unit": 1, "pp_seconds": 60}),
                    person(CALLUP, **{**unit, "line": 1, "pp_unit": 2, "pp_seconds": 50}), person(MOVED, **{**unit, "pair": 1, "pk_unit": 1, "sh_seconds": 30}),
                    person(DEFENSE, **{**unit, "pair": 1}), person(IDLE, **unit), person(GOALIE, **unit)]
        elif "FROM Game.Shifts" in sql:
            shift = lambda i, team, start, end, position="C": {"id": i, "team_id": team, "position": position, "period": 1, "start_s": start, "end_s": end}
            rows = [shift(CENTER, UTA, 0, 60), shift(WING, UTA, 10, 60), shift(CALLUP, UTA, 0, 50), shift(DEFENSE, UTA, 0, 300), shift(MOVED, UTA, 0, 200),
                    shift(IDLE, UTA, 60, 300), shift(20, UTA, 60, 300), shift(21, UTA, 60, 300), shift(GOALIE, UTA, 0, 300, "G"), shift(90, MTL, 0, 300, "G")]
            rows += [shift(i, MTL, 0, 300) for i in range(91, 95)] + [shift(95, MTL, 0, 30), shift(95, MTL, 120, 300)]      # a man short from 0:30 to 2:00
        elif "PlayerTeamHistory" in sql:
            rows = [person(i) for i in (CENTER, WING, DEFENSE, GOALIE, HURT, IDLE)]
        elif "Stats.PlayerGameStats" in sql:
            rows = [{"id": CENTER, "game_id": g, **SKATER, "toi": 1200, "pp_toi": 100} for g in range(1, 13)]
            rows += [{"id": i, "game_id": 2, **SKATER, "goals": 0.0, "toi": 900, "pp_toi": 0} for i in (WING, DEFENSE, CALLUP)]
        elif "FROM Reference.Players WHERE" in sql:
            rows = [{"id": i, "name": NAMES[i][0]} for i in params]
        else:
            raise AssertionError(sql)
        self.description = [(k,) for k in rows[0]]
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


def totals(games, first_id=1):
    rows = []
    for n, (date, home, away, hg, ag) in enumerate(games, first_id):
        for us, them, gf, ga, at_home in ((home, away, hg, ag, True), (away, home, ag, hg, False)):
            rows.append({"game_id": n, "nhl_game_id": 2026020000 + n, "game_date": pd.Timestamp(date), "team_id": us, "opp_id": them,
                         "is_home": at_home, "score": gf, "opp_score": ga, "result": "W" if gf > ga else "L", "shots": 30.0 + gf, "xg": 2.5,
                         "cf_5v5": 40.0, "ca_5v5": 60.0, "high_danger": 8.0, "ppg": 1.0, "starter_id": GOALIE if us in (UTA, OLD_UTA) else None,
                         "f_goals": float(gf), "f_shots": 20.0, "d_goals": 0.0, "d_shots": 8.0, "g_wins": float(gf > ga), "g_goals_against": float(ga)})
    return pd.DataFrame(rows)


@pytest.fixture
def pages(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "FEATURES_DIR", tmp_path)
    write = lambda name, frame: pd.DataFrame(frame).to_parquet(tmp_path / f"{name}.parquet")
    write("team_totals_2026-27", totals(GAMES))
    write("team_totals_2025-26", totals([("2025-11-01", OLD_UTA, DET, 5, 2)], first_id=9))
    stat = lambda season, span, team, gp, value, place: {"season": season, "span": span, "team_id": team, "gp": gp, "wins": 1, "losses": 1, "ot_losses": 0,
                                                         "points": 2.0, "points_rank": 1.0, "cf_pct": value, "cf_pct_rank": place, "pp_goals": 1.0,
                                                         "pp_opps": 4.0, "pk_goals_against": 1.0, "pk_opps": 5.0}
    write("team_advanced", [stat("2026-27", "season", UTA, 2, 40.0, 2.0), stat("2026-27", "season", MTL, 2, 60.0, 1.0),
                            stat("2026-27", "last10", UTA, 2, 40.0, 2.0), stat("2025-26", "season", OLD_UTA, 82, 51.0, 1.0),
                            stat("2025-26", "season", DET, 82, 49.0, 2.0)])
    write("team_standings", {"team": ["UTA"], "division": ["Central"], "division_place": [3], "league_place": [9]})
    write("strength_toi_2026-27", {"player_id": [CENTER], "game_id": [12], "pp_toi": [40.0], "sh_toi": [0.0]})
    write("injury_status", {"player_id": [HURT, CENTER], "status": ["OUT", "ACTIVE"], "gtd": [False, False]})
    start = {"game_id": 1, "player_id": GOALIE, "team_id": UTA, "appeared": True, "is_starter": True, "toi_seconds": 3600, "shots_against": 20,
             "saves": 19, "goals_against": 1, "wins": 1, "losses": 0, "ot_losses": 0, "shutouts": 0}
    write("goalie_starts_2026-27", [start])
    write("advanced_goalies_2026-27", {"player_id": [GOALIE], "game_id": [1], "xga": [1.5]})
    write("player_advanced_goalies", {"player_id": [GOALIE], "season": ["2026-27"], "xga_scale": [2.0]})
    return teamcard.Teams(playercard.Cards(connect=Connection))


def page(pages, scores=Scores, plan=None, team="UTA"):
    out = pages.view(pages.facts(team, TODAY), TODAY, "MON", scores, plan)
    json.dumps(out, allow_nan=False)            # what the server sends: no NaN, no dates
    return out


def rows(t):
    return [dict(zip(t["columns"], r)) for r in t["rows"]]


def test_record_stats_and_seasons(pages):
    out = page(pages)
    assert out["record"] == {"all": [1, 1, 0], "home": [1, 0, 0], "road": [0, 1, 0], "last10": [1, 1, 0]}
    assert out["standing"]["division_place"] == 3 and out["last10_dates"] == ["2026-12-20", "2026-12-22"]
    assert out["stats"]["season"]["cf_pct"] == [40, 2, 50] and out["stats"]["season"]["pp_opps"] == 4
    # Utah's two ids are one team: last season was under the other.
    assert [r["season"] for r in rows(out["seasons"])] == ["2026-27", "2025-26"] and rows(out["seasons"])[1]["cf_pct"] == 51
    assert [g["opp"] for g in rows(out["log"]["2025-26"])] == ["DET"]


def test_games(pages):
    out = page(pages)
    last = rows(out["log"]["2026-27"])[0]
    assert (last["game_id"], last["home"], last["opp"], last["result"], last["us"], last["them"]) == (2026020002, False, "MTL", "L", 2, 4)
    assert (last["shots"], last["shots_against"], last["cf_pct"], last["goalie"]) == (32, 34, 40, "Main Goalie")
    this, coming = out["weeks"]
    assert [(g["date"], g["played"], g.get("score")) for g in this["games"]] == [("2026-12-22", True, "2-4"), ("2026-12-26", False, None)]
    assert [g["opp"] for g in coming["games"]] == ["DET"] and [g["date"] for g in out["upcoming"]] == ["2026-12-26", "2026-12-29"]


def test_what_opponents_score(pages):
    out = page(pages)
    # Montreal's forwards against Utah: 1 and 4 goals on 20 shots.
    assert out["facing"]["F"] == {"value": 15.0, "place": 1, "average": 15.0}
    assert out["facing"]["G"]["value"] == pytest.approx((-3 + 3 - 2) / 2)
    assert out["upcoming"][0]["matchup"]["F"] == 1 and out["upcoming"][1]["matchup"] is None      # Detroit has not played


def test_a_scored_stat_the_games_lack_is_not_priced(pages):
    class Odd:
        skaters, goalies = {"goals": 4.0, "faceoff_dots": 1.0}, Scores.goalies
    assert set(page(pages, Odd)["facing"]) == {"G"}


def test_players(pages):
    out = page(pages)
    skaters, goalies = {r["name"]: r for r in rows(out["skaters"])}, {r["name"]: r for r in rows(out["goalies"])}
    # The call-up is only in the last lineup; the one since signed elsewhere, and the healthy one who never played, are out.
    assert set(skaters) == {"Cee Center", "Lou Wing", "Dee Fense", "Call Up"}
    center = skaters["Cee Center"]
    assert (center["gp"], center["fp"], center["fp_per_game"], center["fp_last10"]) == (12, 60, 5, 5)
    assert center["pp_toi_pg"] == 95                                            # the on-ice stats' where they have the game
    assert goalies["Main Goalie"]["gsax"] == 2 and goalies["Main Goalie"]["fp"] == 2
    assert goalies["Hurt Goalie"]["status"] == "OUT" and goalies["Hurt Goalie"]["gp"] == 0 and goalies["Hurt Goalie"]["fp"] is None


def test_lines(pages):
    lines = page(pages)["lines"]
    assert lines["forwards"][0] == [WING, CENTER, CALLUP] and lines["pairs"][0] == [DEFENSE, MOVED]
    # At 5v5 from 0:10 to 0:30 and 2:00 to 3:20 (0:00 to 0:10 is four men on five); a man up from 0:30 to 2:00, less 0:50 to 1:00 with four of ours.
    assert lines["toi"][CENTER] == [20, 20, 10] and lines["toi"][MOVED] == [100, 80, 10] and GOALIE not in lines["toi"]
    assert len(lines["forwards"]) == 1 and lines["others"] == [IDLE]            # no empty lines; no one dressed is lost
    # By the shifts: 40 and 20 of the 280 seconds its skaters played a man up (the stored times say 90, 60 and 50).
    assert [(p["players"], p["share"]) for p in lines["power_plays"]] == [([CENTER, WING], 14), ([CALLUP], 7)]
    assert lines["penalty_kills"] == [{"players": [MOVED], "share": 4}]          # 10 of 240 a man short: 0:00 to 0:10, and from 3:20 on
    assert lines["goalies"] == [{"id": GOALIE, "starts": 2}] and lines["opp"] == "MTL" and lines["home"] is False


def test_penalty_kill_units_the_data_split():
    p = lambda i, unit, seconds, position="C": {"id": i, "pk_unit": unit, "sh_seconds": seconds, "position": position}
    whole = [p(1, 1, 90), p(2, 1, 80), p(3, 1, 90, "D"), p(4, 1, 85, "D")]
    ids = lambda units: [[x["id"] for x in unit] for unit in units]
    assert ids(teamcard.kill_units(whole)) == [[1, 2, 3, 4], []]
    split = whole + [p(5, 2, 70, "D"), p(6, 2, 60, "D"), p(7, None, 50), p(8, None, 40), p(9, None, 0), p(10, None, 300, "G")]
    assert ids(teamcard.kill_units(split)) == [[1, 2, 3, 4], [7, 8, 5, 6]]
    assert ids(teamcard.kill_units([p(1, None, 20)])) == [[], []]               # too little time short-handed to tell


def test_power_play_units_the_data_split():
    p = lambda i, unit, seconds, position="C": {"id": i, "pp_unit": unit, "pp_seconds": seconds, "position": position}
    split = [p(1, 2, 149), p(2, 2, 148), p(3, 1, 147), p(4, 1, 147), p(5, 1, 147), *(p(i, None, 40 - i) for i in range(6, 12)), p(99, None, 179, "G")]
    assert [[x["id"] for x in u] for u in teamcard.power_units(split)] == [[1, 2, 3, 4, 5], [6, 7, 8, 9, 10]]
    whole = [p(i, 1 + (i > 5), 100 - i) for i in range(1, 10)]                  # five and four: as stored
    assert [len(u) for u in teamcard.power_units(whole)] == [5, 4]


def test_owners(pages):
    held = lambda i, **more: {"player_id": i, "positions": "C", **more}
    plan = {"team": "Mine", "opponent": "Theirs", "roster": [held(CENTER)], "opponent_roster": [held(WING)],
            "free_agents": [held(CALLUP, on_waivers=True)], "other_rosters": [{"team": "Third", "players": [held(DEFENSE), held(99)]}]}
    owners = page(pages, plan=plan)["owners"]
    assert owners[str(CENTER)]["mine"] and owners[str(WING)]["opponent"] and owners[str(DEFENSE)]["team"] == "Third"
    assert owners[str(CALLUP)]["team"] is None and owners[str(CALLUP)]["waivers"] and set(owners) == {str(i) for i in (CENTER, WING, DEFENSE, CALLUP)}
    assert page(pages)["owners"] is None                                        # no plan yet


def test_without_a_league(pages):
    out = page(pages, scores=None)
    assert out["facing"] is None and out["owners"] is None and out["scoring"] is False and out["upcoming"][0]["matchup"] is None
    assert "fp" not in out["skaters"]["columns"] and "fp" not in out["goalies"]["columns"]
    assert rows(out["goalies"])[1]["status"] == "OUT"                           # injuries need no league


def test_before_the_first_nightly(pages, tmp_path):
    for f in tmp_path.glob("*.parquet"):
        f.unlink()
    out = page(pages)
    assert out["stats"] == {"season": None, "last10": None} and out["facing"] is None and out["standing"] is None
    assert out["log"]["2026-27"]["rows"] == [] and out["last10_dates"] is None and len(out["skaters"]["rows"]) == 4


def test_read_once_and_unknown_teams(pages):
    before = Connection.opened
    pages.facts("uta", TODAY), pages.facts("UTA", TODAY)
    assert Connection.opened == before + 1 and pages.facts("XXX", TODAY) is None and len(pages.kept) == 1


def test_endpoint(pages, server_app, added_league, make_user, monkeypatch):
    _, call, _ = server_app
    stubbed = pages.facts
    monkeypatch.setattr(teamcard.Teams, "facts", lambda self, team, today: stubbed(team, TODAY))
    got = call("GET", "/team/uta")
    assert got.status_code == 200 and got.json()["league"] is None and got.json()["team"] == "UTA" and got.json()["facing"] is None
    _, cookie = make_user(added_league.name)
    mine = call("GET", "/team/UTA", cookie).json()                              # a league with no plan yet
    assert mine["league"] == added_league.name and mine["scoring"] is True and mine["owners"] is None
    assert call("GET", "/team/XXX").status_code == 404
    assert call("GET", f"/team/UTA?league={added_league.name}").status_code == 404


def test_database_down_is_a_503(server_app, monkeypatch):
    def refuse():
        raise pyodbc.OperationalError("08001", "no server")
    _, call, _ = server_app
    monkeypatch.setattr(teamcard.Teams, "facts", teamcard.Teams(playercard.Cards(connect=refuse)).facts)
    got = call("GET", "/team/UTA")
    assert got.status_code == 503 and "08001" not in got.text


# ---------- GET /teams ----------

def everyone(pages, scores=Scores, starts_on="MON"):
    out = pages.everyone(pages.calendar(TODAY), TODAY, starts_on, scores)
    json.dumps(out, allow_nan=False)
    return out, {t["team"]: t for t in out["teams"]}


def test_every_team_agrees_with_its_page(pages):
    out, teams = everyone(pages)
    one = page(pages)
    uta = teams["UTA"]
    assert list(teams) == ["DET", "MTL", "UTA"]                     # who plays this season: Utah once, not its old id
    assert uta["standing"] == one["standing"] and uta["record"] == one["record"]["all"] and (uta["gp"], uta["points"]) == (2, 2)
    assert out["stats"] == ["cf_pct"] and uta["season"] == [one["stats"]["season"]["cf_pct"][:2]] and uta["last10"] == [[40, 2]]
    assert uta["facing"] == {g: [f["value"], f["place"]] for g, f in one["facing"].items()}
    assert out["average"] == {g: f["average"] for g, f in one["facing"].items()}
    assert teams["DET"]["season"] is None and teams["DET"]["record"] == [0, 0, 0] and teams["DET"]["facing"] is None     # no game yet
    assert teams["MTL"]["standing"] is None


def test_every_team_s_weeks(pages):
    out, teams = everyone(pages)
    assert [(w["from"], w["to"]) for w in out["weeks"]] == [("2026-12-21", "2026-12-27"), ("2026-12-28", "2027-01-03")]
    assert out["weeks"][0]["nights"]["2026-12-22"] == 1 and out["weeks"][0]["nights"]["2026-12-23"] == 0 and out["light"] == 7
    assert teams["UTA"]["games"] == [{"date": "2026-12-22", "opp": "MTL", "home": False}, {"date": "2026-12-26", "opp": "MTL", "home": True},
                                     {"date": "2026-12-29", "opp": "DET", "home": False}]        # the 20th was last week
    sunday, _ = everyone(pages, starts_on="SUN")
    assert sunday["weeks"][0]["from"] == "2026-12-20" and len(sunday["weeks"][1]["nights"]) == 7


def test_the_next_games_past_the_two_weeks(pages, monkeypatch):
    monkeypatch.setitem(globals(), "GAMES", [("2026-12-20", UTA, MTL, 3, 1)])
    calendar = pages.calendar(TODAY)
    calendar["games"] += [{"date": d, "home_id": MTL, "away_id": DET} for d in ("2027-01-10", "2027-01-12", "2027-01-14")]
    teams = {t["team"]: t for t in pages.everyone(calendar, TODAY)["teams"]}
    assert [g["date"] for g in teams["MTL"]["games"]] == ["2026-12-26", "2027-01-10"]
    assert [g["date"] for g in teams["DET"]["games"]] == ["2026-12-29", "2027-01-10"]


def test_every_team_without_a_league_or_files(pages, tmp_path):
    out, teams = everyone(pages, scores=None)
    assert out["scoring"] is False and out["average"] is None and all(t["facing"] is None for t in out["teams"])
    assert teams["UTA"]["season"] == [[40, 2]]
    for f in tmp_path.glob("*.parquet"):
        f.unlink()
    bare, teams = everyone(pages)
    assert bare["stats"] == [] and teams["UTA"]["season"] is None and teams["UTA"]["standing"] is None and len(teams["UTA"]["games"]) == 3


def test_calendar_is_read_once(pages):
    before = Connection.opened
    pages.calendar(TODAY), pages.calendar(TODAY)
    assert Connection.opened == before + 1
    pages.calendar(TODAY + dt.timedelta(days=1))
    assert Connection.opened == before + 2


def test_teams_endpoint(pages, server_app, added_league, make_user, monkeypatch):
    _, call, _ = server_app
    calendar = pages.calendar(TODAY)
    monkeypatch.setattr(teamcard.Teams, "calendar", lambda self, today: calendar)
    got = call("GET", "/teams")
    assert got.status_code == 200 and got.json()["league"] is None and len(got.json()["teams"]) == 3 and got.json()["scoring"] is False
    _, cookie = make_user(added_league.name)
    assert call("GET", "/teams", cookie).json()["league"] == added_league.name
    assert call("GET", f"/teams?league={added_league.name}").status_code == 404

    def refuse():
        raise pyodbc.OperationalError("08001", "no server")
    monkeypatch.undo()
    monkeypatch.setattr(teamcard.Teams, "calendar", teamcard.Teams(playercard.Cards(connect=refuse)).calendar)
    down = call("GET", "/teams")
    assert down.status_code == 503 and "08001" not in down.text
