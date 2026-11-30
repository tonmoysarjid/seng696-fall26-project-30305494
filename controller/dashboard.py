from aiohttp import web

MANAGERS = {"ADMIN", "SUPERADMIN"}


class DashboardController:
    def __init__(self, timetable, coordinator, agent_directory):
        self.timetable = timetable
        self.coordinator = coordinator
        self.agent_directory = agent_directory

    async def page(self, request):
        return self.context(request)

    async def agents(self, request):
        manager = request["signed_in_user"]["role"] in MANAGERS
        return {"agents": self.agent_directory.overview(manager)}

    async def update(self, request):
        if request["signed_in_user"]["role"] not in MANAGERS:
            raise web.HTTPForbidden()
        # The coordinator serializes runs and room closures in one process.
        if self.coordinator.scheduling.locked():
            return self.context(request, error="Scheduling is already running.")
        form = await request.post()
        action = form.get("action")
        if action == "seed":
            error = self.timetable.load_demo()
        elif action == "schedule":
            approved_cohorts = form.getall("approved_cohorts", [])
            if any(not isinstance(cohort, str) or not cohort for cohort in approved_cohorts):
                return self.context(request, error="Choose valid cohorts for automatic assignment.")
            error = await self.coordinator.schedule(assign_missing=True, approved_cohorts=approved_cohorts)
        elif action == "assign_lecturer" and all(
            isinstance(form.get(key), str) and form[key] for key in ("course_id", "lecturer_id")
        ):
            error = await self.coordinator.schedule(
                lecturer_assignment=(form["course_id"], form["lecturer_id"])
            )
        elif action == "close_room" and isinstance(form.get("room_id"), str) and form["room_id"]:
            error = await self.coordinator.schedule(close_room=form["room_id"])
        elif action == "withdraw" and all(isinstance(form.get(key), str) and form[key] for key in ("lecturer_id", "slot_id")):
            error = await self.coordinator.schedule(
                withdraw={"lecturer_id": form["lecturer_id"], "slot_id": form["slot_id"]}
            )
        else:
            return self.context(request, error="Choose a scheduling action.")
        if error:
            return self.context(request, error=error.replace("_", " ").capitalize() if error.isupper() else error)
        panel = "scheduling" if action == "seed" else "timetable"
        return web.HTTPSeeOther(f"/dashboard#{panel}")

    def context(self, request, error=None):
        user = request["signed_in_user"]
        manager = user["role"] in MANAGERS
        context = self.timetable.dashboard(request.query.get("cohort", ""), manager, request.query.get("lecturer", ""))
        return {
            **context, "user": user, "manager": manager, "error": error,
            "agent_names": self.agent_directory.names,
            "agent_overview": self.agent_directory.overview(manager),
        }
