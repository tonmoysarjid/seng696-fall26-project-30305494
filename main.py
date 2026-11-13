import argparse
import asyncio
from pathlib import Path

import spade
from spade.agent import Agent
from spade.behaviour import CyclicBehaviour

from services.database import DatabaseService

PROJECT_DIR = Path(__file__).resolve().parent
database = DatabaseService(PROJECT_DIR / "databases" / "timetabling.sqlite3")


async def login_page(request):
    return {}


class WebAgent(Agent):
    class DummyBehaviour(CyclicBehaviour):
        async def run(self):
            await asyncio.sleep(5)

    async def setup(self):
        self.add_behaviour(self.DummyBehaviour())


async def main():
    agent = WebAgent("agent@localhost", "password")
    await agent.start()

    agent.web.add_get("/login", login_page, "timetabling_login.html")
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
