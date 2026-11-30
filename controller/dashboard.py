from aiohttp import web

MANAGERS = {"ADMIN", "SUPERADMIN"}
SCHEDULING_ISSUES = {
    "COHORT_APPROVAL_REQUIRED": "Choose an eligible cohort in Scheduling or set a target year on the course.",
    "COHORT_BUSY": "The cohort already has a class in the proposed slot.",
    "COHORT_STUDY_YEAR_CHANGED": "The proposed cohort no longer matches the course’s target year.",
    "COHORT_UNAVAILABLE": "The proposed cohort is unavailable for the current term.",
    "COURSE_CHANGED": "The course changed during scheduling. Review it and run scheduling again.",
    "LECTURER_ACCOUNT_UNAVAILABLE": "The proposed lecturer account is inactive or unavailable.",
    "LECTURER_ASSIGNMENT_REQUIRED": "Run scheduling to let the agents choose an active lecturer, or assign one on the course.",
    "LECTURER_AVAILABILITY_REQUIRED": "No eligible lecturer has marked a time slot available in My availability.",
    "LECTURER_BUSY": "The proposed lecturer already has a class in that slot.",
    "LECTURER_UNAVAILABLE": "The proposed lecturer is unavailable in that slot.",
    "NO_FEASIBLE_CANDIDATE": "No combination of lecturer, cohort, room and time met the course requirements.",
    "REPLY_TIMEOUT": "An agent did not respond in time. Run scheduling again.",
    "ROOM_BUSY": "The proposed room is already booked in that slot.",
    "ROOM_CAPACITY": "The proposed room is too small for the course enrolment.",
    "ROOM_EQUIPMENT": "The proposed room is missing required equipment.",
    "ROOM_UNAVAILABLE": "The proposed room is closed or unavailable in that slot.",
    "TIME_SLOT_UNAVAILABLE": "The proposed time slot is unavailable.",
}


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
        for course in context.get("unresolved", []):
            course["issues"] = [
                SCHEDULING_ISSUES.get(reason, reason.replace("_", " ").capitalize() if reason.isupper() else reason)
                for reason in dict.fromkeys(course["reasons"])
            ]
        return {
            **context, "user": user, "manager": manager, "error": error,
            "agent_names": self.agent_directory.names,
            "agent_overview": self.agent_directory.overview(manager),
        }
