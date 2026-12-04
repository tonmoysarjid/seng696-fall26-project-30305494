from aiohttp import web

EVENT_LABELS = {
    "PROPOSE": "Proposed a class slot",
    "HOLD": "Checked a resource reservation",
    "PREPARE": "Prepared a reservation",
    "DECISION": "Applied a scheduling decision",
    "COMMIT": "Confirmed an assignment",
    "LECTURER_ASSIGNED": "Assigned a lecturer to a course",
    "COHORT_ASSIGNED": "Assigned a cohort to a course",
    "ABORT": "Rejected a proposal",
    "PUBLISHED": "Published a class",
    "INVALIDATED": "Removed a disrupted assignment",
    "CANCEL": "Released a reservation",
}
ROLE_SUMMARIES = {
    "A1": ("Course Representative", "Combines lecturer and room options with cohort constraints, then ranks and proposes assignments."),
    "A2": ("Lecturer Representative", "Maintains lecturer availability, offers free teaching slots and reserves teaching time."),
    "A3": ("Room Representative", "Offers available rooms that meet capacity and equipment requirements, then reserves them."),
    "A4": ("Timetable Coordinator", "Checks cohort conflicts, records decisions, and publishes confirmed classes."),
}
ACTION_LABELS = {
    "rank": "Ranking candidate slots",
    "lecturer_options": "Finding available lecturers",
    "room_options": "Finding suitable rooms",
    "propose": "Requesting resource offers",
    "hold": "Checking a reservation",
    "prepare": "Preparing a reservation",
    "decision": "Applying a decision",
    "cancel": "Releasing a reservation",
    "close": "Recording a room closure",
    "free_room": "Identifying room bookings to release",
    "validate_assignment": "Checking the selected lecturer account",
    "balance_load": "Comparing course loads and finding feasible transfers",
    "withdraw": "Updating lecturer availability",
    "set_availability": "Updating lecturer availability",
    "schedule": "Coordinating a scheduling run",
    "repair": "Coordinating a timetable repair",
}


class AgentsController:
    def __init__(self, agents, timetable):
        self.agents = agents
        self.timetable = timetable
        self.names = {agent.participant: agent.display_name for agent in agents}

    async def cover(self, request):
        return {"roles": list(ROLE_SUMMARIES.values())}

    def overview(self, show_details=False):
        latest = self.timetable.latest_agent_activity()
        cards = []
        for agent in self.agents:
            actor = agent.participant
            role, responsibility = ROLE_SUMMARIES[actor]
            running = agent.is_alive()
            action = ACTION_LABELS.get(agent.current_action) if running else None
            event = latest.get(actor)
            detail = " · ".join(filter(None, (event["course"], event["reason"]))) if event and show_details else ""
            cards.append({
                "id": actor, "name": agent.display_name, "role": role, "responsibility": responsibility,
                "state": "working" if action else "ready" if running else "stopped",
                "status": action or ("Ready" if running else "Stopped"),
                "last_task": ACTION_LABELS.get(agent.last_action, ""),
                "action_count": agent.action_count,
                "latest": self.event_label(event) if event else "No recorded activity",
                "sequence": event["sequence"] if event else None,
                "detail": detail,
                "timestamp": event["timestamp"] if event else "",
                "local_time": event["local_time"] if event else "",
            })
        return cards

    @staticmethod
    def event_label(event):
        return EVENT_LABELS.get(event["event"], event["event"].replace("_", " ").capitalize())

    def snapshot(self, selected=None):
        return {
            "agents": [
                {
                    **card,
                    "jid": str(agent.jid),
                    "running": card["state"] != "stopped",
                }
                for card, agent in zip(self.overview(show_details=True), self.agents, strict=True)
            ],
            "events": [
                {
                    **row,
                    "name": self.names.get(row["actor"], row["actor"]),
                    "label": self.event_label(row),
                }
                for row in self.timetable.agent_activity(selected)
            ],
        }

    async def page(self, request):
        return {**self.snapshot(), "user": request["signed_in_user"], "manager": True}

    async def activity(self, request):
        selected = request.query.get("agent")
        if selected and selected not in self.names:
            raise web.HTTPBadRequest()
        return self.snapshot(selected or None)
