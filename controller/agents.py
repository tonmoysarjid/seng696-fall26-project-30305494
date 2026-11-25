from aiohttp import web

EVENT_LABELS = {
    "PROPOSE": "Proposed a class slot",
    "HOLD": "Checked a resource reservation",
    "PREPARE": "Prepared a reservation",
    "DECISION": "Applied a scheduling decision",
    "COMMIT": "Confirmed an assignment",
    "ABORT": "Rejected a proposal",
    "PUBLISHED": "Published a class",
    "INVALIDATED": "Removed a disrupted assignment",
    "CANCEL": "Released a reservation",
}


class AgentsController:
    def __init__(self, agents, timetable):
        self.agents = agents
        self.timetable = timetable
        self.names = {agent.participant: agent.display_name for agent in agents}

    def snapshot(self, selected=None):
        return {
            "agents": [
                {
                    "id": agent.participant,
                    "name": agent.display_name,
                    "jid": str(agent.jid),
                    "running": agent.is_alive(),
                }
                for agent in self.agents
            ],
            "events": [
                {
                    **row,
                    "name": self.names.get(row["actor"], row["actor"]),
                    "label": EVENT_LABELS.get(row["event"], row["event"].replace("_", " ").capitalize()),
                }
                for row in self.timetable.agent_activity(selected)
            ],
        }

    async def page(self, request):
        return self.snapshot()

    async def activity(self, request):
        selected = request.query.get("agent")
        if selected and selected not in self.names:
            raise web.HTTPBadRequest()
        return self.snapshot(selected or None)
