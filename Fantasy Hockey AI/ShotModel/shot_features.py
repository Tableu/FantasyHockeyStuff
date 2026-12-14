"""Features for the expected-goals model, one row per unblocked shot attempt.

Pure pandas, no database: the same function builds the training table (train_xg.py, read-only
connection) and scores new games inside the ingestion pipeline (pipeline/nhl_pipeline/calc/
xg_model.py loads this file by path), so a shot is described the same way in both places.

Inputs (column names as in the NHLStats tables):
  shots: ShotID, PlayID, GameID, TeamID, HomeTeamID, PeriodNumber, PeriodTimeSeconds,
         ShotType, XCoordinate, YCoordinate (normalised: attacking right), DistanceFeet,
         AngleDegrees, StrengthCode, IsBlocked
  plays: PlayID, GameID, PeriodNumber, PeriodTimeSeconds, EventType, TeamID,
         XCoordinate, YCoordinate (raw rink coordinates)

StrengthCode is the NHL situationCode: away goalie, away skaters, home skaters, home goalie.
"""

import numpy as np
import pandas as pd

SHOT_TYPES = ["wrist", "snap", "slap", "backhand", "tip-in", "deflected", "wrap-around", "bat", "poke", "between-legs", "cradle", "other"]
PREV_TYPES = ["shot-on-goal", "missed-shot", "blocked-shot", "goal", "faceoff", "hit", "giveaway", "takeaway", "other"]
SHOT_EVENTS = {"shot-on-goal", "missed-shot", "blocked-shot", "goal"}

FEATURES = [
    "distance", "angle", "x", "abs_y", "shot_type",
    "shooter_skaters", "defender_skaters", "empty_net_against", "own_net_empty",
    "prev_type", "prev_same_team", "prev_seconds", "prev_distance", "prev_x",
    "rebound", "rush", "period_ot",
]
CATEGORICAL = ["shot_type", "prev_type"]


def _digit(code: pd.Series, i: int) -> pd.Series:
    return pd.to_numeric(code.astype(str).str.zfill(4).str[i], errors="coerce")


def build(shots: pd.DataFrame, plays: pd.DataFrame, keep_blocked: bool = False) -> pd.DataFrame:
    """Feature frame indexed like the unblocked rows of `shots` (ShotID kept as a column);
    keep_blocked=True keeps blocked attempts too (scoring chances count them)."""
    plays = plays.sort_values(["GameID", "PlayID"], kind="mergesort").copy()
    grp = plays.groupby(["GameID", "PeriodNumber"], sort=False)
    for col in ("EventType", "TeamID", "PeriodTimeSeconds", "XCoordinate", "YCoordinate"):
        plays[f"prev_{col}"] = grp[col].shift(1)
    prev = plays.set_index("PlayID")[[c for c in plays.columns if c.startswith("prev_")] + ["XCoordinate", "YCoordinate"]]
    prev = prev.rename(columns={"XCoordinate": "raw_x", "YCoordinate": "raw_y"})

    s = shots.copy() if keep_blocked else shots[shots["IsBlocked"].astype(int) == 0].copy()
    s = s.join(prev, on="PlayID")

    home = s["TeamID"] == s["HomeTeamID"]
    code = s["StrengthCode"]
    away_g, away_sk, home_sk, home_g = (_digit(code, i) for i in range(4))
    out = pd.DataFrame(index=s.index)
    out["ShotID"] = s["ShotID"].values
    out["distance"] = pd.to_numeric(s["DistanceFeet"], errors="coerce").astype(float)
    out["angle"] = pd.to_numeric(s["AngleDegrees"], errors="coerce").astype(float).abs()
    out["x"] = pd.to_numeric(s["XCoordinate"], errors="coerce").astype(float)
    out["abs_y"] = pd.to_numeric(s["YCoordinate"], errors="coerce").astype(float).abs()
    st = s["ShotType"].fillna("other").str.lower()
    out["shot_type"] = pd.Categorical(st.where(st.isin(SHOT_TYPES), "other"), categories=SHOT_TYPES)
    out["shooter_skaters"] = np.where(home, home_sk, away_sk)
    out["defender_skaters"] = np.where(home, away_sk, home_sk)
    out["empty_net_against"] = (np.where(home, away_g, home_g) == 0).astype(int)
    out["own_net_empty"] = (np.where(home, home_g, away_g) == 0).astype(int)

    pt = s["prev_EventType"].fillna("other")
    out["prev_type"] = pd.Categorical(pt.where(pt.isin(PREV_TYPES), "other"), categories=PREV_TYPES)
    out["prev_same_team"] = (s["prev_TeamID"] == s["TeamID"]).astype(int)
    secs = (s["PeriodTimeSeconds"] - s["prev_PeriodTimeSeconds"]).astype(float)
    out["prev_seconds"] = secs.clip(lower=0, upper=120)
    dx = s["raw_x"].astype(float) - s["prev_XCoordinate"].astype(float)
    dy = s["raw_y"].astype(float) - s["prev_YCoordinate"].astype(float)
    out["prev_distance"] = np.sqrt(dx ** 2 + dy ** 2)
    # Normalise the previous event's x to the shooter's attacking direction (shot raw x vs normalised x).
    flip = np.sign(s["raw_x"].astype(float) * out["x"])
    flip = flip.where(flip != 0, 1.0)
    out["prev_x"] = s["prev_XCoordinate"].astype(float) * flip
    shot_prev = s["prev_EventType"].isin(SHOT_EVENTS)
    out["rebound"] = (shot_prev & (out["prev_same_team"] == 1) & (secs <= 3)).astype(int)
    out["rush"] = ((out["prev_x"] < 25) & (secs <= 4)).astype(int)
    out["period_ot"] = (s["PeriodNumber"] >= 4).astype(int)
    return out


def matrix(features: pd.DataFrame) -> pd.DataFrame:
    return features[FEATURES]


# Scoring chances, as Natural Stat Trick defines them (its glossary, after War-on-Ice; read
# 2026-12-13, plan stat-verification). Each attempt taken in the offensive zone gets a value from
# where it was recorded -- 3 in the green slot, 2 in the red areas, 1 in the yellow rest of the
# zone -- plus 1 if it is a rebound, plus 1 if it is a rush shot, minus 1 if it was blocked.
# Attempts from the attacking team's neutral or defensive zone are not chances at all. A scoring
# chance is value >= 2, a high-danger chance value >= 3.
#   rebound: within 3 s of another blocked, missed or saved attempt (either team), no stoppage between
#   rush:    within 4 s of any event in the shooting team's neutral or defensive zone, no stoppage between
# Zone outlines read off NST's danger-zones.png (normalised coordinates, attacking right: blue line
# x = 25, top of the circles 54, faceoff dots 69, goal line 89):
#   3: 69 <= x <= 89, |y| <= 9
#   2: 44 <= x < 69 with |y| <= 9; 54 <= x <= 69 with |y| <= 22; 69 < x <= 89 with
#      |y| <= 22 - 0.65 (x - 69) (the wedge narrows from the dots to the posts)
#   1: the rest of x >= 25
STOPPAGE_EVENTS = {"stoppage", "faceoff", "goal", "period-start", "period-end", "penalty", "game-end",
                   "shootout-complete"}
REBOUND_FROM = {"shot-on-goal", "missed-shot", "blocked-shot"}


def chance_events(shots: pd.DataFrame, plays: pd.DataFrame) -> pd.DataFrame:
    """NST's rebound and rush flags for every attempt in `shots` (blocked included):
    a frame with ShotID, rebound, rush, x, abs_y, in_offensive_zone."""
    plays = plays.sort_values(["GameID", "PlayID"], kind="mergesort").reset_index(drop=True)
    shots = shots.copy()
    raw_x = shots["PlayID"].map(plays.set_index("PlayID")["XCoordinate"]).astype(float)
    norm_x = pd.to_numeric(shots["XCoordinate"], errors="coerce").astype(float)
    flip = np.sign(raw_x * norm_x)
    shots["flip"] = flip.where(flip != 0, 1.0).fillna(1.0)
    shot_flip = dict(zip(shots["PlayID"], shots["flip"]))
    rebound, rush = {}, {}
    for (_game, _period), d in plays.groupby(["GameID", "PeriodNumber"], sort=False):
        events = list(zip(d["PlayID"], d["EventType"], d["PeriodTimeSeconds"], d["XCoordinate"]))
        last_stop = -1.0          # time of the latest stoppage seen so far
        last_attempt = None       # time of the latest blocked/missed/saved attempt since then
        window = []               # (time, raw x) of events since the latest stoppage
        for play_id, event, t, x in events:
            t = float(t) if t is not None and not pd.isna(t) else None
            if play_id in shot_flip and t is not None:
                f = shot_flip[play_id]
                rebound[play_id] = int(last_attempt is not None and t - last_attempt <= 3)
                rush[play_id] = int(any(t - et <= 4 and ex is not None and not pd.isna(ex) and float(ex) * f < 25
                                        for et, ex, pid in window if pid != play_id))
            if event in STOPPAGE_EVENTS:
                last_stop, last_attempt, window = (t if t is not None else last_stop), None, []
                continue
            if t is not None:
                window = [w for w in window if t - w[0] <= 4] + [(t, x, play_id)]
                if event in REBOUND_FROM:
                    last_attempt = t
    out = pd.DataFrame({"ShotID": shots["ShotID"].values})
    out["rebound"] = shots["PlayID"].map(rebound).fillna(0).astype(int).values
    out["rush"] = shots["PlayID"].map(rush).fillna(0).astype(int).values
    out["x"] = norm_x.values
    out["abs_y"] = pd.to_numeric(shots["YCoordinate"], errors="coerce").astype(float).abs().values
    return out


def danger(x, abs_y, rebound, rush, blocked) -> np.ndarray:
    """NST danger value; NaN-free: an attempt outside the offensive zone gets 0 (never a chance)."""
    x, abs_y = np.asarray(x, dtype=float), np.asarray(abs_y, dtype=float)
    green = (x >= 69) & (x <= 89) & (abs_y <= 9)
    wedge = (x > 69) & (x <= 89) & (abs_y <= 22 - 0.65 * (x - 69))
    red = ((x >= 44) & (x < 69) & (abs_y <= 9)) | ((x >= 54) & (x <= 69) & (abs_y <= 22)) | wedge
    base = np.where(green, 3, np.where(red, 2, 1))
    value = base + np.asarray(rebound) + np.asarray(rush) - np.asarray(blocked)
    return np.where(x >= 25, value, 0)
