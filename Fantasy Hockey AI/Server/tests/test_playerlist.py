"""The Players tab's answer (playerlist.py, GET /nhl-players), offline: the nightly's files written to a
temporary folder."""

import datetime as dt
import json

import pandas as pd
import pytest

import livepaths
import paths
import playercard
import playerlist

TODAY = dt.date(2026, 12, 25)
CENTER, NAMESAKE, ROOKIE, GOALIE, OLD = range(1, 6)
COUNTS = {"goals": 5.0, "assists": 6.0, "ppp": 2.0, "shp": 0.0, "shots": 40.0, "hits": 3.0, "blocks": 4.0, "pim": 2.0}


def write(folder, name, rows):
    pd.DataFrame(rows).to_parquet(folder / f"{name}.parquet")


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(paths, "FEATURES_DIR", tmp_path)
    monkeypatch.setattr(livepaths, "injury_status", lambda: tmp_path / "injury_status.parquet")
    write(tmp_path, "players", [{"player_id": i, "name": n, "position": p, "nhl_id": x} for i, n, p, x in (
        (CENTER, "Elias Pettersson", "C", 8480012.0), (NAMESAKE, "Elias Pettersson", "D", 8483678.0), (ROOKIE, "New Kid", "L", None),
        (GOALIE, "Main Goalie", "G", 8471111.0), (OLD, "Last Year", "C", 1.0))])
    write(tmp_path, "teams", [{"team_id": 10, "team": "VAN"}, {"team_id": 11, "team": "DET"}])
    write(tmp_path, "player_teams", [{"player_id": i, "season": "2026-27", "team_id": t, "start_date": dt.date(2026, m, 1)}
                                     for i, t, m in ((CENTER, 11, 12), (CENTER, 10, 9), (NAMESAKE, 10, 9), (GOALIE, 11, 9))])
    write(tmp_path, "advanced_skaters_2026-27", [{"player_id": i, "gp": 12, "toi": 12 * 1200.0, **COUNTS, "goals": g}
                                                 for i, g in ((CENTER, 5.0), (NAMESAKE, 1.0), (ROOKIE, 0.0))])
    write(tmp_path, "recent_skaters_2026-27", [{"player_id": CENTER, "gp": 10, "toi": 9000.0, **COUNTS, "goals": 4.0}])
    line = lambda i, season="2026-27", pct=80.6: {"player_id": i, "season": season, "gp": 12, "ixg_pg": 0.31239, "ixg_pg_pct": pct}
    write(tmp_path, "player_advanced_skaters", [line(CENTER), line(CENTER, "2025-26"), line(NAMESAKE, pct=5.0),
                                                line(ROOKIE, pct=float("nan")), line(OLD, "2025-26")])
    write(tmp_path, "player_last10_skaters", [line(CENTER, pct=99.0)])
    start = {"appeared": True, "is_starter": True, "player_id": GOALIE, "toi_seconds": 3600, "goals_against": 2, "saves": 28,
             "wins": 1, "losses": 0, "ot_losses": 0, "shutouts": 0}
    write(tmp_path, "goalie_starts_2026-27", [{**start, "game_date": pd.Timestamp(f"2026-12-{d}"), **more} for d, more in (
        ("01", {}), ("10", {}), ("12", {"is_starter": False, "toi_seconds": 1200, "wins": 0, "saves": 9}),
        ("14", {"wins": 0, "losses": 1, "goals_against": 5}), ("16", {"appeared": False, "wins": 0}))])
    goalie = {"player_id": GOALIE, "season": "2026-27", "gp": 4, "starts": 3, "sv_pct": 90.0, "sv_pct_pct": 50.0}
    write(tmp_path, "player_advanced_goalies", [goalie])
    write(tmp_path, "player_last10_goalies", [{**goalie, "first_date": dt.date(2026, 12, 10), "last_date": dt.date(2026, 12, 14)}])
    write(tmp_path, "injury_status", [{"player_id": CENTER, "status": "OUT", "gtd": False}, {"player_id": GOALIE, "status": "ACTIVE", "gtd": True},
                                      {"player_id": NAMESAKE, "status": "ACTIVE", "gtd": False}])
    return tmp_path


def answer(files, plan=None):
    out = playerlist.Everyone.view(playerlist.Everyone(files).players(TODAY), plan)
    json.dumps(out, allow_nan=False)            # what the server sends: no NaN, no dates
    return out


def test_skaters(folder):
    got = answer(playercard.Files())["skaters"]
    assert got["columns"] == playerlist.SKATER_COUNTS + ["ixg_pg"] and got["stats"] == ["ixg_pg"]
    by_id = {p["id"]: p for p in got["players"]}
    assert set(by_id) == {CENTER, NAMESAKE, ROOKIE}                      # not last year's
    center = by_id[CENTER]
    assert (center["team"], center["status"], center["nhl_id"]) == ("DET", "OUT", 8480012)      # traded in December
    assert center["season"] == {"values": [12, 5, 6, 11, 2, 0, 40, 3, 4, 2, 1200, 0.312], "percentiles": [81]}
    assert center["last10"] == {"values": [10, 4, 6, 10, 2, 0, 40, 3, 4, 2, 900, 0.312], "percentiles": [99]}
    assert by_id[NAMESAKE]["season"]["values"][1] == 1 and by_id[NAMESAKE]["status"] is None    # the same name, his own numbers
    assert by_id[ROOKIE]["team"] is None and by_id[ROOKIE]["nhl_id"] is None and by_id[ROOKIE]["last10"] is None
    assert by_id[ROOKIE]["season"]["percentiles"] == [None]


def test_a_luck_stat_comes_with_his_usual(folder):
    line = {"player_id": CENTER, "season": "2026-27", "gp": 12, "ipp": 70.0, "ipp_pct": 80.0, "ipp_usual": 65.25}
    write(folder, "player_advanced_skaters", [line])
    write(folder, "player_last10_skaters", [{k: v for k, v in line.items() if k != "ipp_usual"}])      # a file from before it
    got = answer(playercard.Files())["skaters"]
    assert got["columns"][-2:] == ["ipp", "ipp_usual"] and got["stats"] == ["ipp"]
    assert got["players"][0]["season"]["values"][-2:] == [70, 65.25] and got["players"][0]["last10"]["values"][-1] is None


def test_a_goalie_s_last_ten_are_starts(folder):
    got = answer(playercard.Files())["goalies"]
    assert got["columns"] == playerlist.GOALIE_COUNTS + ["sv_pct"]
    goalie = got["players"][0]
    assert goalie["status"] == "GTD"
    assert goalie["season"]["values"] == [4, 2, 1, 0, 0, round(11 * 3600 / 12000, 2), 93, 90]
    assert goalie["last10"]["values"] == [2, 1, 1, 0, 0, 3.5, 56, 90]    # the relief on the 12th is not a start


def test_owners(folder):
    files, held = playercard.Files(), lambda *ids: [{"player_id": i} for i in ids]
    assert answer(files)["owners"] is None
    plan = {"team": "Mine", "opponent": "Theirs", "roster": held(CENTER), "opponent_roster": held(GOALIE), "free_agents": held(NAMESAKE),
            "other_rosters": [{"team": "Third", "players": held(OLD)}]}
    assert answer(files, plan)["owners"] == {CENTER: 1, GOALIE: "Theirs", NAMESAKE: 0, OLD: "Third"}


def test_built_again_when_a_file_changes(folder):
    everyone = playerlist.Everyone(playercard.Files())
    first = everyone.players(TODAY)
    assert everyone.players(TODAY) is first
    write(folder, "injury_status", [{"player_id": CENTER, "status": "DTD", "gtd": False}, {"player_id": OLD, "status": "ACTIVE", "gtd": False}])
    assert next(p for p in everyone.players(TODAY)["skaters"]["players"] if p["id"] == CENTER)["status"] == "DTD"


def test_before_the_nightly_s_files(folder):
    for f in ("player_last10_skaters", "player_last10_goalies", "injury_status", "recent_skaters_2026-27"):
        (folder / f"{f}.parquet").unlink()
    got = answer(playercard.Files())
    assert len(got["skaters"]["players"]) == 3 and got["skaters"]["players"][0]["last10"] is None
    for f in folder.glob("*.parquet"):
        f.unlink()
    got = answer(playercard.Files())
    assert got["skaters"]["players"] == got["goalies"]["players"] == [] and got["season_name"] == "2026-27"


def test_endpoint(folder, server_app, added_league, make_user):
    _, call, _ = server_app
    got = call("GET", "/nhl-players")
    assert got.status_code == 200 and got.json()["league"] is None and got.json()["owners"] is None
    assert got.json()["photos"].startswith("https://assets.nhle.com/mugs/nhl/")
    _, cookie = make_user(added_league.name)
    assert call("GET", "/nhl-players", cookie).json()["league"] == added_league.name
    assert call("GET", f"/nhl-players?league={added_league.name}").status_code == 404
