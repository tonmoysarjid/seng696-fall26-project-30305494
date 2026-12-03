from urllib.parse import urlencode

from aiohttp import web


class LecturersController:
    def __init__(self, lecturers, coordinator):
        self.lecturers = lecturers
        self.coordinator = coordinator

    async def page(self, request):
        return {"lecturers": self.lecturers.list_lecturers()}

    async def availability_page(self, request):
        return self.availability_context(request, self.own_lecturer(request))

    async def managed_availability_page(self, request):
        lecturer = self.managed_lecturer(request)
        if lecturer is None:
            return {
                "managed": True,
                "lecturers": self.lecturers.list_lecturers(),
                "lecturer_not_found": bool(request.query.get("id")),
            }
        return self.availability_context(request, lecturer, managed=True)

    def own_lecturer(self, request):
        lecturer = self.lecturers.lecturer(email=request["signed_in_user"]["email"])
        if lecturer is None or not lecturer["active"]:
            raise web.HTTPForbidden()
        return lecturer

    def managed_lecturer(self, request):
        if request["signed_in_user"]["role"] not in {"ADMIN", "SUPERADMIN"}:
            raise web.HTTPForbidden()
        return self.lecturers.lecturer(lecturer_id=request.query.get("id"))

    def availability_context(self, request, lecturer, *, managed=False, error=None):
        path = "/lecturers/availability" if managed else "/availability"
        query = {"id": lecturer["id"]} if managed else {}
        slots_by_day = self.lecturers.availability(lecturer["id"])
        return {
            "slots_by_day": slots_by_day,
            "has_available_slots": any(slot["allowed"] for slots in slots_by_day.values() for slot in slots),
            "managed": managed,
            "lecturer": lecturer,
            "availability_url": f"{path}?{urlencode(query)}" if query else path,
            "edit_url": f"{path}?{urlencode({**query, 'view': 'edit'})}",
            "timetable_url": f"/dashboard?{urlencode({'lecturer': lecturer['id']})}#timetable",
            "editing": lecturer["active"] and (request.query.get("view") == "edit" or bool(error)),
            "error": error,
            "availability_saved": request.query.get("saved") == "1",
            "notice": {
                "1": "Availability saved. The agents checked the timetable for changes.",
                "unchanged": "There were no availability changes to save.",
            }.get(request.query.get("saved")),
        }

    async def save_availability(self, request):
        return await self.save_for_lecturer(request, self.own_lecturer(request))

    async def save_managed_availability(self, request):
        lecturer = self.managed_lecturer(request)
        if lecturer is None:
            raise web.HTTPNotFound()
        return await self.save_for_lecturer(request, lecturer, managed=True)

    async def save_for_lecturer(self, request, lecturer, *, managed=False):
        if not lecturer["active"]:
            raise web.HTTPForbidden()
        form = await request.post()
        before = form.getall("was_available", [])
        after = form.getall("available", [])
        if any(not isinstance(slot, str) or not slot for slot in (*before, *after)):
            raise web.HTTPBadRequest()
        error = await self.coordinator.auto_schedule(
            f"{lecturer['name']} availability updated" if managed else "Lecturer availability updated",
            availability={"lecturer_id": lecturer["id"], "before": before, "after": after}
        )
        if error and error != "AVAILABILITY_UNCHANGED":
            message = {
                "LECTURER_ACCOUNT_UNAVAILABLE": "The lecturer account is unavailable.",
                "TIME_SLOT_UNAVAILABLE": "One or more time slots changed. Review the list and try again.",
            }.get(error, "Availability could not be saved. Try again.")
            return self.availability_context(request, lecturer, managed=managed, error=message)
        saved = "unchanged" if error else "1"
        if managed:
            return web.HTTPSeeOther(f"/lecturers/availability?{urlencode({'id': lecturer['id'], 'saved': saved})}")
        return web.HTTPSeeOther(f"/availability?saved={saved}")
