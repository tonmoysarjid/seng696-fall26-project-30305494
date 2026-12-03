import re
from functools import partial
from urllib.parse import urlencode

from aiohttp import web

from controller.dashboard import SCHEDULING_ISSUES
from services.cohorts import STUDY_YEARS


class CoursesController:
    def __init__(self, courses, coordinator):
        self.courses = courses
        self.coordinator = coordinator

    async def page(self, request):
        view = request.query.get("view")
        if view == "edit":
            return self.edit_context(request.query.get("id", ""))
        if view == "delete":
            course = self.courses.get_course(request.query.get("id", ""))
            if course is None:
                raise web.HTTPNotFound()
            return {"confirm_remove": course}
        if view == "create":
            return {"creating": True, **self.courses.form_options()}
        if view in ("unassign-cohorts", "unassign-lecturers"):
            return {"confirm_unassign": view.removeprefix("unassign-")}
        return self.list_context(request)

    def list_context(self, request):
        created = request.query.get("created") == "1"
        result = self.courses.scheduling_result(
            request.query.get("course"), request.query.get("run"),
        ) if created else None
        if result:
            result["issues"] = [SCHEDULING_ISSUES.get(reason, reason) for reason in dict.fromkeys(result["reasons"])]
        return {
            "courses": self.courses.list_courses(),
            "created": created,
            "creation_result": result,
            "removal_result": self.courses.removal_result(request.query["removed"]) if request.query.get("removed") else None,
            "updated": request.query.get("updated") == "1",
            "cohorts_unassigned": request.query.get("cohorts_unassigned") == "1",
            "lecturers_unassigned": request.query.get("lecturers_unassigned") == "1",
        }

    def edit_context(self, code):
        course = self.courses.get_course(code)
        if course is None:
            raise web.HTTPNotFound()
        legacy_year = course["target_year"] if course["target_year"] not in STUDY_YEARS else None
        return {
            "editing": True, "legacy_year": legacy_year, **dict(course),
            **self.courses.form_options(course["lecturer_id"], course["cohort_id"]),
        }

    async def save(self, request):
        form = await request.post()
        action = form.get("action")
        if action == "delete":
            code = form.get("course_id")
            if not isinstance(code, str) or not code:
                raise web.HTTPBadRequest()
            course = self.courses.get_course(code)
            if course is None:
                raise web.HTTPNotFound()
            error = await self.coordinator.auto_schedule(
                f"{course['name']} removed", configuration_change=partial(self.courses.remove_course, code=code),
            )
            if error:
                return {"confirm_remove": course, "error": error}
            return web.HTTPSeeOther(f"/courses?{urlencode({'removed': code})}")
        if action in ("unassign_cohorts", "unassign_lecturers"):
            change = self.courses.unassign_cohorts if action == "unassign_cohorts" else self.courses.unassign_lecturers
            trigger = "Course cohorts unassigned" if action == "unassign_cohorts" else "Course lecturers unassigned"
            error = await self.coordinator.schedule(configuration_change=change, trigger=trigger)
            if error:
                return {**self.list_context(request), "error": error}
            return web.HTTPSeeOther(f"/courses?{action.removeprefix('unassign_')}_unassigned=1")
        fields = {
            field: form.get(field, "")
            for field in ("code", "name", "lecturer_id", "cohort_id", "enrolment", "target_year")
        }
        edit_id = form.get("edit_id", "")
        if not isinstance(edit_id, str):
            raise web.HTTPBadRequest()
        context = self.edit_context(edit_id) if edit_id else {"creating": True, **self.courses.form_options()}
        if edit_id:
            fields["code"] = edit_id
        if not all(isinstance(value, str) for value in fields.values()):
            return {**context, "error": "Complete all course fields."}
        enrolment = fields["enrolment"]
        context.update(fields)
        if not re.fullmatch(r"[0-9]{1,19}", enrolment):
            return {**context, "error": "Enter a positive enrolment count."}
        if fields["target_year"] and fields["target_year"] not in map(str, STUDY_YEARS) and (
            context.get("legacy_year") is None or fields["target_year"] != str(context["legacy_year"])
        ):
            return {**context, "error": "Choose a target study year from Year 1 to Year 4."}
        fields["target_year"] = int(fields["target_year"]) if fields["target_year"] else None
        fields["enrolment"] = int(enrolment)
        if edit_id:
            change = partial(self.courses.update_course, **fields)
        else:
            def change(db):
                return self.courses.create_course(**fields, connection=db)
        trigger = f"{fields['name']} {'updated' if edit_id else 'added'}"
        error = await self.coordinator.auto_schedule(trigger, configuration_change=change)
        if error:
            return {**context, "error": error}
        if edit_id:
            return web.HTTPSeeOther("/courses?updated=1")
        query = urlencode({"created": 1, "course": fields["code"].strip().upper(), "run": self.coordinator.workflow["epoch_id"]})
        return web.HTTPSeeOther(f"/courses?{query}")
