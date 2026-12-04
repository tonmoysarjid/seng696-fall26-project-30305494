from aiohttp import web

MANAGERS = {"ADMIN", "SUPERADMIN"}
SCHEDULING_ISSUES = {
    "COHORT_APPROVAL_REQUIRED": "The course needs an eligible cohort.",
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
    "NO_ROOM_WITH_CAPACITY": "No open room has enough seats for this course’s enrolment.",
    "NO_ALTERNATIVE_ROOM_WITH_CAPACITY": "No other open room has enough seats for this course’s enrolment.",
    "REPLY_TIMEOUT": "An agent did not respond in time.",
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
        data = {"agents": self.agent_directory.overview(manager)}
        if manager:
            data["workflow"] = dict(self.coordinator.workflow)
        return data

    async def activity(self, request):
        if request["signed_in_user"]["role"] not in MANAGERS:
            raise web.HTTPForbidden()
        return {"activity_events": self.activity_events(self.timetable.agent_activity())}

    def activity_events(self, rows):
        events = []
        for entry in rows:
            event = entry["event"]
            reason = entry["reason"]
            if event in {"ABORT", "INVALIDATED", "CANCEL"} or (
                reason and event in {"PROPOSE", "HOLD", "PREPARE", "DECISION"}
            ):
                kind = "repair"
            elif event in {"COMMIT", "PUBLISHED", "LECTURER_ASSIGNED", "COHORT_ASSIGNED"}:
                kind = "outcome"
            else:
                kind = "check"
            if reason and event not in {"LECTURER_ASSIGNED", "COHORT_ASSIGNED"} and reason.isupper() and "_" in reason:
                reason = SCHEDULING_ISSUES.get(reason, reason.replace("_", " ").capitalize())
            events.append({
                **entry, "reason": reason, "kind": kind,
                "label": self.agent_directory.event_label(entry),
                "agent": self.agent_directory.names.get(entry["actor"], entry["actor"]),
            })
        return events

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
            if not error:
                error = await self.coordinator.auto_schedule("Sample timetable loaded")
        elif action == "retry":
            error = await self.coordinator.auto_schedule("Scheduling retried")
        elif action == "redistribute_lecturers":
            error = await self.coordinator.schedule(balance_load=True, trigger="Lecturer workloads rebalanced")
        elif action in ("schedule", "save_automation"):
            approved_cohorts = form.getall("approved_cohorts", [])
            if any(not isinstance(cohort, str) or not cohort for cohort in approved_cohorts):
                return self.context(request, error="Choose valid cohorts for automatic assignment.")
            if action == "save_automation":
                error = await self.coordinator.save_automation_cohorts(approved_cohorts)
            else:
                error = await self.coordinator.schedule(assign_missing=True, approved_cohorts=approved_cohorts)
        elif action == "assign_lecturer" and all(
            isinstance(form.get(key), str) and form[key] for key in ("course_id", "lecturer_id")
        ):
            error = await self.coordinator.auto_schedule(
                "Lecturer assignment changed",
                lecturer_assignment=(form["course_id"], form["lecturer_id"])
            )
        elif action in ("close_room", "free_room") and isinstance(form.get("room_id"), str) and form["room_id"]:
            trigger = "Room closed" if action == "close_room" else "Room freed up"
            error = await self.coordinator.auto_schedule(trigger, **{action: form["room_id"]})
        elif action == "withdraw" and all(isinstance(form.get(key), str) and form[key] for key in ("lecturer_id", "slot_id")):
            error = await self.coordinator.auto_schedule(
                "Lecturer availability changed",
                withdraw={"lecturer_id": form["lecturer_id"], "slot_id": form["slot_id"]}
            )
        elif action == "resolve_cohort" and all(
            isinstance(form.get(key), str) and form[key] for key in ("session_id", "epoch_id", "cohort_id")
        ):
            error = await self.coordinator.resolve_course_cohort(form["session_id"], form["epoch_id"], form["cohort_id"])
        else:
            return self.context(request, error="Choose a scheduling action.")
        if error:
            return self.context(request, error=error.replace("_", " ").capitalize() if error.isupper() else error)
        panel = "repairs" if action in ("close_room", "free_room", "withdraw", "assign_lecturer") else "scheduling"
        return web.HTTPSeeOther(f"/dashboard#{panel}")

    def context(self, request, error=None):
        user = request["signed_in_user"]
        manager = user["role"] in MANAGERS
        personal_timetable = user["role"] == "LECTURER"
        workflow = dict(self.coordinator.workflow) if manager else {}
        context = self.timetable.dashboard(
            "" if personal_timetable else request.query.get("cohort", ""),
            manager,
            "" if personal_timetable else request.query.get("lecturer", ""),
            epoch_id=workflow.get("epoch_id"),
            lecturer_email=user["email"] if personal_timetable else None,
        )
        if manager:
            context["workflow"] = workflow
            context["automation_cohorts"] = self.coordinator.automation_cohorts()
            context["activity_events"] = self.activity_events(context["trace"])
        for course in context.get("unresolved", []):
            course["cohort_options"] = [
                cohort for cohort in context["scheduling_cohorts"]
                if course["target_year"] is None or cohort["year"] == course["target_year"]
            ] if "COHORT_APPROVAL_REQUIRED" in course["reasons"] and not course["cohort"] else []
            course["issues"] = [
                SCHEDULING_ISSUES.get(reason, reason.replace("_", " ").capitalize() if reason.isupper() else reason)
                for reason in dict.fromkeys(course["reasons"])
            ]
        return {
            **context, "user": user, "manager": manager, "personal_timetable": personal_timetable, "error": error,
            "agent_names": self.agent_directory.names,
            "agent_overview": self.agent_directory.overview(manager),
        }
