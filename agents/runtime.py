import os
import secrets

import spade

from agents.coordinator import CoordinatorAgent
from agents.course import CourseAgent
from agents.lecturer import LecturerAgent
from agents.room import RoomAgent
from controller.routes import register_web_routes
from services.auth import AuthService
from services.timetable import TimetableService


async def run_timetabling(database, project_dir):
    xmpp_password = os.getenv("TIMETABLING_XMPP_PASSWORD")
    agents = [
        agent_type(f"{name}@localhost", xmpp_password or secrets.token_urlsafe(), database)
        for name, agent_type in (
            ("course", CourseAgent),
            ("lecturer", LecturerAgent),
            ("room", RoomAgent),
            ("coordinator", CoordinatorAgent),
        )
    ]
    coordinator = agents[-1]
    started = []
    try:
        for agent in agents:
            await agent.start()
            started.append(agent)
        await coordinator.recover_at_startup()
        register_web_routes(coordinator.web, AuthService(database), TimetableService(database), coordinator, agents)
        coordinator.web.app.router.add_static("/assets", project_dir / "assets")
        await coordinator.web.start(
            hostname="127.0.0.1",
            port=10000,
            templates_path=str(project_dir / "templates"),
        )
        print("University Timetabling is running at http://127.0.0.1:10000/")
        await spade.wait_until_finished(coordinator)
    finally:
        for agent in reversed(started):
            if agent.is_alive():
                await agent.stop()
            agent.container.unregister(str(agent.jid))
