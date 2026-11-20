import argparse
from pathlib import Path

import spade

from agents.web_agent import WebAgent
from controller.routes import register_web_routes
from services.auth import AuthService
from services.database import DatabaseService

PROJECT_DIR = Path(__file__).resolve().parent
database = DatabaseService(PROJECT_DIR / "databases" / "data" / "timetabling.sqlite3")


async def main():
    agent = WebAgent("agent@localhost", "password")
    await agent.start()

    register_web_routes(agent.web, AuthService(database))
    agent.web.app.router.add_static("/assets", PROJECT_DIR / "assets")
    await agent.web.start(
        hostname="127.0.0.1",
        port=10000,
        templates_path=str(PROJECT_DIR / "templates"),
    )
    print("Login page running at http://127.0.0.1:10000/login")

    await spade.wait_until_finished(agent)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--init-db", action="store_true", help="Initialize SQLite and exit")
    args = parser.parse_args()
    database.initialize()
    if args.init_db:
        print(f"SQLite database ready at {database.path}")
    else:
        spade.run(main(), embedded_xmpp_server=True)
