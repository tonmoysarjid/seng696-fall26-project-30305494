from aiohttp import web

from services.cohorts import ACADEMIC_TERMS, FIRST_ENTRY_YEAR, calgary_date, entry_sessions


class CohortsController:
    def __init__(self, cohorts, coordinator):
        self.cohorts = cohorts
        self.coordinator = coordinator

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
        return self.list_context(request)

    def list_context(self, request):
        academic_term, cohorts = self.cohorts.list_cohorts()
        term, year = academic_term.split()
        return {
            "cohorts": cohorts, "academic_term": academic_term, "term": term, "term_year": year,
            "terms": ACADEMIC_TERMS, "first_entry_year": FIRST_ENTRY_YEAR,
            "created": request.query.get("created") == "1",
            "updated": request.query.get("updated") == "1",
            "term_saved": request.query.get("term_saved") == "1",
        }

    async def save(self, request):
        form = await request.post()
        if form.get("action") == "set_term":
            term, year = form.get("term"), form.get("term_year")
            if (
                not isinstance(term, str) or term not in ACADEMIC_TERMS or not isinstance(year, str)
                or len(year) != 4 or not year.isascii() or not year.isdecimal() or int(year) < FIRST_ENTRY_YEAR
                or (int(year) == FIRST_ENTRY_YEAR and term != "Fall")
            ):
                return {**self.list_context(request), "error": "Choose Fall 2023 or a later academic term."}
            def change_term(db):
                self.cohorts.set_current_term(term, int(year), connection=db)

            error = await self.coordinator.auto_schedule("Academic term updated", configuration_change=change_term)
            if error:
                return {**self.list_context(request), "error": error}
            return web.HTTPSeeOther("/cohorts?term_saved=1")
        edit_id = form.get("edit_id", "")
        if not isinstance(edit_id, str):
            raise web.HTTPBadRequest()
        context = self.edit_context(edit_id) if edit_id else self.create_context()
        code, name = edit_id or form.get("code", ""), form.get("name", "")
        if not isinstance(code, str) or not isinstance(name, str):
            return {**context, "error": "Enter a cohort code and choose an entry session."}
        context.update(code=code, name=name)
        def change_cohort(db):
            return self.cohorts.save_cohort(code, name, edit=bool(edit_id), connection=db)

        trigger = "Cohort updated" if edit_id else "Cohort added"
        error = await self.coordinator.auto_schedule(trigger, configuration_change=change_cohort)
        if error:
            return {**context, "error": error}
        return web.HTTPSeeOther("/cohorts?updated=1" if edit_id else "/cohorts?created=1")
