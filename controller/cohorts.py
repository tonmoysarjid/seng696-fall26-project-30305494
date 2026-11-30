from aiohttp import web

from services.cohorts import calgary_date, entry_sessions


class CohortsController:
    def __init__(self, cohorts):
        self.cohorts = cohorts

    def edit_context(self, cohort_id):
        cohort = self.cohorts.get_cohort(cohort_id)
        if cohort is None:
            raise web.HTTPNotFound()
        sessions = entry_sessions(calgary_date())
        if cohort["name"] not in sessions:
            sessions.insert(0, cohort["name"])
        return {"editing": True, "code": cohort["id"], "name": cohort["name"], "entry_sessions": sessions}

    @staticmethod
    def create_context():
        return {"creating": True, "entry_sessions": entry_sessions(calgary_date())}

    async def page(self, request):
        view = request.query.get("view")
        if view == "edit":
            return self.edit_context(request.query.get("id", ""))
        if view == "create":
            return self.create_context()
        return {
            "cohorts": self.cohorts.list_cohorts(),
            "created": request.query.get("created") == "1",
            "updated": request.query.get("updated") == "1",
        }

    async def save(self, request):
        form = await request.post()
        edit_id = form.get("edit_id", "")
        if not isinstance(edit_id, str):
            raise web.HTTPBadRequest()
        context = self.edit_context(edit_id) if edit_id else self.create_context()
        code, name = edit_id or form.get("code", ""), form.get("name", "")
        if not isinstance(code, str) or not isinstance(name, str):
            return {**context, "error": "Enter a cohort code and choose an entry session."}
        context.update(code=code, name=name)
        error = self.cohorts.save_cohort(code, name, edit=bool(edit_id))
        if error:
            return {**context, "error": error}
        return web.HTTPSeeOther("/cohorts?updated=1" if edit_id else "/cohorts?created=1")
