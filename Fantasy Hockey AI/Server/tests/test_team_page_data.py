"""The team page's stored numbers (plan team-page, step 1), offline: a game's power-play chances from
the NHL's feed (ModelFeatures/build_power_play_chances.py) and the ranked stats made of the teams'
games (build_team_totals.py)."""

import pandas as pd
import pytest
from test_player_page_data import load  # noqa: F401 -- the fixture


@pytest.fixture
def feed(load):  # noqa: F811
    return load("build_power_play_chances")


@pytest.fixture
def totals(load):  # noqa: F811
    return load("build_team_totals")


def rail(away, home):
    return {"teamGameStats": [{"category": "sog", "awayValue": 20, "homeValue": 30},
                              {"category": "powerPlay", "awayValue": away, "homeValue": home}]}


def test_chances_of_a_game(feed):
    assert feed.chances(rail("1/2", "0/3")) == {"away_goals": 1, "away_chances": 2, "home_goals": 0, "home_chances": 3}
    # Three goals on one five-minute major: more goals than chances is a real game.
    assert feed.chances(rail("3/1", "0/0"))["away_goals"] == 3
    for odd in ({}, {"teamGameStats": []}, rail("", "0/3"), rail("1", "0/3"), rail(None, "0/3")):
        assert feed.chances(odd) is None


def test_an_unread_game_is_left_for_the_next_night(feed, monkeypatch):
    def down(url):
        raise OSError("no network")
    monkeypatch.setattr(feed, "read", down)
    assert feed.one_game(2026020001) is None


def game(game_id, date, home, away, last_period="REG", **over):
    """Two rows, as team_totals has them; `over` {column: (home, away)}."""
    base = {"score": (3, 1), "goals": (3, 1), "shots": (30, 20), "xg": (2.5, 1.5), "high_danger": (10, 5), "attempts": (60, 40),
            "ppg": (1, 0), "pp_xg": (0.5, 0.2), "pp_toi": (240.0, 120.0), "pp_goals_feed": (1, 0), "pp_chances": (2.0, 1.0),
            "cf_5v5": (45, 30), "ca_5v5": (30, 45), "gf_5v5": (2, 1), "ga_5v5": (1, 2), "sf_5v5": (20, 15), "sa_5v5": (15, 20),
            "xgf_5v5": (1.8, 1.2), "xga_5v5": (1.2, 1.8), "hdf_5v5": (8, 4), "hda_5v5": (4, 8), "goalie_xga": (1.5, 2.5),
            "goalie_shots_against": (20, 30), "goalie_saves": (19, 27), "goalie_goals_against": (1, 3), "hits": (20, 25),
            "blocks": (10, 12), "pim": (4, 6), **over}
    rows = []
    for side, (us, them) in enumerate(((home, away), (away, home))):
        r = {"game_id": game_id, "nhl_game_id": game_id, "game_date": pd.Timestamp(date), "team_id": us, "opp_id": them,
             "is_home": side == 0, **{k: v[side] for k, v in base.items()}}
        r["opp_score"] = base["score"][1 - side]
        r["result"] = "W" if r["score"] > r["opp_score"] else "L" if last_period == "REG" else "OTL"
        rows.append(r)
    return rows


def test_rates_against_and_special_teams(totals):
    t = pd.DataFrame(game(1, "2026-10-01", 1, 2) + game(2, "2026-10-03", 1, 2, last_period="OT", score=(2, 3), goals=(2, 3)))
    r = totals.rates(totals.against(t))
    one, two = r.loc[1], r.loc[2]
    assert (one.gp, one.wins, one.losses, one.ot_losses, one.points) == (2, 1, 0, 1, 3) and two.points == 2
    assert one.goals_pg == 2.5 and one.goals_against_pg == two.goals_pg == 2
    assert one.cf_pct == 60 and one.cf_pct + two.cf_pct == 100
    assert one.pp_pct == 50 and one.pp_goals_60 == pytest.approx(3600 * 2 / 480)
    # Short-handed is the other team's power play.
    assert one.pk_pct == 100 and two.pk_pct == 50 and two.pk_ga_60 == one.pp_goals_60 and two.pk_opps_pg == 2
    assert one.pdo == pytest.approx(1000 * (4 / 40 + 1 - 2 / 30)) and r.gsax.sum() == pytest.approx(0)


def test_a_game_without_chances_only_leaves_pp_and_pk(totals):
    t = pd.DataFrame(game(1, "2026-10-01", 1, 2) + game(2, "2026-10-03", 1, 2, pp_chances=(float("nan"),) * 2, pp_goals_feed=(float("nan"),) * 2))
    one = totals.rates(totals.against(t)).loc[1]
    assert one.pp_pct == 50 and one.pp_opps_pg == 2 and one.goals_pg == 3


def test_results(totals):
    t = pd.DataFrame({"score": [3, 1, 1, 1], "opp_score": [2, 2, 2, 2], "last_period": ["REG", "REG", "SO", "OT"],
                      "ot_empty_net": [False, False, False, True]})
    assert list(totals.results(t)) == ["W", "L", "OTL", "L"]        # the last: goalie pulled in overtime


def test_ranks_and_last_ten(totals):
    rows = [r for i in range(12) for r in game(i, f"2026-10-{i + 1:02d}", 1, 2, **({"goals": (0, 5)} if i < 2 else {}))]
    table = totals.advanced({"2025-26": pd.DataFrame(rows[:4]), "2026-27": pd.DataFrame(rows)})
    assert list(zip(table["season"], table["span"])) == [("2025-26", "season")] * 2 + [("2026-27", "season")] * 2 + [("2026-27", "last10")] * 2
    ten = table[table["span"] == "last10"].set_index("team_id")
    assert ten.loc[1, "gp"] == 10 and ten.loc[1, "goals_pg"] == 3            # the two 0-5 losses are older
    assert ten.loc[1, "goals_pg_rank"] == 1 and ten.loc[1, "goals_against_pg_rank"] == 1        # fewer against is better
    assert ten.loc[2, "pk_opps_pg_rank"] == 2 and ten.loc[1, "pk_opps_pg_rank"] == 1
