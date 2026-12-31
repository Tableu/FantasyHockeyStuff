"""Today's game and ice time beside each player (today.py, roster.py, players.py; plan pc-layout.md)."""

import datetime as dt
import json

import pandas as pd

import games
import paths
import planpass
import players
import playerlist
import roster
import today
import test_no_league as feeds

DAY = "2026-12-25"
GAME = {"id": 1, "state": "FUT", "start_utc": "2026-12-26T00:00:00Z", "home": True, "vs": "BOS"}


def row(player_id, positions="C", **over):
    return {"player_id": player_id, "player": f"Some Player{player_id} (MTL)", "positions": positions, "rate": 3.0,
            "per_game": 2.0, "plays_tonight": 0.5, "ros_points": 100, "on_ir": False, "status": None,
            "stats": {"gp": 2, "goals": 1}, **over}


def plan(**over):
    return {"game_date": DAY, "team": "Mine", "roster": [row(1), row(2, "G"), row(3, back="2026-12-30")],
            "opponent_roster": [], "free_agents": [row(4)], "goalie_line": 4.0, "goalie_starts": {},
            "lineup_now": [], "bench_now": [f"Some Player{i} (MTL)" for i in (1, 2, 3)], **over}


def test_projections_are_his_pages():
    of = today.of(plan(), DAY, {"MTL": GAME})
    assert of(1, "MTL") == {"game": GAME, "projected": 2.0, "start": None, "out": False}
    assert (of(2, "MTL")["projected"], of(2, "MTL")["start"]) == (2.0, 0.5)       # half a start of 4 points
    assert of(3, "MTL")["out"] and of(3, "MTL")["projected"] == 0
    assert of(4, "MTL")["projected"] == 2.0                                     # a free agent too


def test_no_game_no_feed_no_plan():
    assert today.of(plan(), DAY, {})(1, "MTL") == {"game": None, "projected": None, "start": None, "out": False}
    assert today.of(plan(), DAY, None)(1, "MTL")["projected"] == 2.0            # the NHL out of reach: still projected
    assert today.of(None, DAY, {"MTL": GAME})(1, "MTL") == {"game": GAME, "projected": None, "start": None, "out": False}
    assert today.of(plan(game_date="2026-12-26"), DAY, {"MTL": GAME})(1, "MTL")["projected"] is None    # tomorrow's plan


class Weights:
    skaters, goalies = {"goals": 4}, {"wins": 3}


def test_rows_carry_today_and_ice_time():
    of = today.of(plan(), DAY, {"MTL": GAME})
    mine = roster.roster_view(plan(), Weights, [], today=of, ice_time={1: 1200})
    by_id = {r["player_id"]: r for g in mine["groups"] for r in g["rows"]}
    assert by_id[1]["season"]["toi_pg"] == 1200 and by_id[1]["today"]["game"] == GAME
    assert "toi_pg" not in by_id[2]["season"] and by_id[3]["season"]["toi_pg"] is None
    (free,) = players.players_view(plan(), Weights, None, today=of, ice_time={4: 900})["rows"]
    assert free["season"]["toi_pg"] == 900 and free["today"]["projected"] == 2.0


def test_ice_time_is_a_game():
    class Files:
        def read(self, path):
            assert path == paths.FEATURES_DIR / "advanced_skaters_2026-27.parquet"
            return pd.DataFrame({"player_id": [1, 2], "toi": [2401, 0], "gp": [2, 0]})
    assert playerlist.ice_time(Files(), dt.date(2026, 12, 25)) == {1: 1200}


def test_endpoints(server_app, added_league, make_user, monkeypatch, tmp_path):
    worker, call, _ = server_app
    feeds.stub_feeds(monkeypatch)
    monkeypatch.setattr(games.Owners, "_nhl_ids", lambda self, path: {})
    day = worker.today().isoformat()
    edm = [{**row(1), "player": "Connor McDavid (EDM)"}]
    saved = tmp_path / "plan.json"
    saved.write_text(json.dumps(plan(game_date=day, roster=edm, free_agents=edm, bench_now=["Connor McDavid (EDM)"])), encoding="utf-8")
    monkeypatch.setattr(planpass, "saved_plans", lambda league, d: [saved] if d.isoformat() == day else [])
    _, cookie = make_user(added_league.name)
    got = call("GET", "/roster", cookie).json()
    assert got["today"] == {"date": day, "games": True}
    (him,) = got["groups"][0]["rows"]
    assert him["today"]["game"]["vs"] == "CGY" and him["today"]["projected"] == 2.0
    assert call("GET", "/players", cookie).json()["rows"][0]["today"]["game"]["state"] == "LIVE"
