"""Read-only connection to NHLStats for fitting the shot (xG) model.

Same pattern as ModelFeatures/nhlstats_db.py: the read-only FantasyAssistant login
(db_datareader), credentials in the gitignored databaseCredentials.txt beside this file
(one sqlcmd line). Nothing here imports nhl_pipeline.

NHLSTATS_DB_SERVER replaces the file's -S, NHLSTATS_DB_NAME its -d (a scratch copy such as
NHLStats_fix on the same server).
"""

import argparse
import os
import shlex
from pathlib import Path

import pyodbc

CREDENTIALS_PATH = Path(__file__).resolve().parent / "databaseCredentials.txt"


def connection_string(path: Path = CREDENTIALS_PATH) -> str:
    if not path.exists():
        raise SystemExit(
            f"{path} not found -- create it with one line: "
            "sqlcmd -S <server> -U FantasyAssistant -P <password> -d NHLStats"
        )
    tokens = shlex.split(path.read_text(encoding="utf-8").strip())  # tokens[0] == "sqlcmd"
    parser = argparse.ArgumentParser()
    for flag in ("-S", "-U", "-P", "-d"):
        parser.add_argument(flag)
    args, _ = parser.parse_known_args(tokens[1:])
    server = os.environ.get("NHLSTATS_DB_SERVER") or args.S
    database = os.environ.get("NHLSTATS_DB_NAME") or args.d
    return (
        "DRIVER={ODBC Driver 18 for SQL Server};"
        f"SERVER={server};DATABASE={database};UID={args.U};PWD={args.P};"
        "Encrypt=yes;TrustServerCertificate=yes;"
    )


def connect() -> pyodbc.Connection:
    return pyodbc.connect(connection_string())
