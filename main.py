import argparse
import os
from pathlib import Path

import spade

from agents.runtime import run_timetabling
from services.database import DatabaseService

PROJECT_DIR = Path(__file__).resolve().parent
database = DatabaseService(
    PROJECT_DIR / os.getenv("TIMETABLING_DB_PATH", "databases/data/timetabling.sqlite3")
)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--init-db", action="store_true", help="Initialize SQLite and exit")
    args = parser.parse_args()
    database.initialize()
    if args.init_db:
        print(f"SQLite database ready at {database.path}")
    else:
        spade.run(run_timetabling(database, PROJECT_DIR), embedded_xmpp_server=True)
