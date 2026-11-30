import re
from functools import partial

from aiohttp import web


class CoursesController:
    def __init__(self, courses, coordinator):
        self.courses = courses
        self.coordinator = coordinator

    async def page(self, request):
        if request.query.get("view") == "edit":
            return self.edit_context(request.query.get("id", ""))
        if request.query.get("view") == "create":
            return {"creating": True, **self.courses.form_options()}
        return {
            "courses": self.courses.list_courses(),
            "created": request.query.get("created") == "1",
            "updated": request.query.get("updated") == "1",
        }

    def edit_context(self, code):
        course = self.courses.get_course(code)
        if course is None:
            raise web.HTTPNotFound()
        return {"editing": True, **dict(course), **self.courses.form_options(course["lecturer_id"])}

    async def save(self, request):
        form = await request.post()
        fields = {
            field: form.get(field, "")
            for field in ("code", "name", "lecturer_id", "cohort_id", "enrolment")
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
        fields["enrolment"] = int(enrolment)
        if edit_id:
            change = partial(self.courses.update_course, **fields)
            error = await self.coordinator.schedule(configuration_change=change)
        else:
            error = self.courses.create_course(**fields)
        if error:
            return {**context, "error": error}
        return web.HTTPSeeOther("/courses?updated=1" if edit_id else "/courses?created=1")
