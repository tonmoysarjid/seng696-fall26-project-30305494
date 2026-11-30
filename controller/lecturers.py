from aiohttp import web


class LecturersController:
    def __init__(self, lecturers, coordinator):
        self.lecturers = lecturers
        self.coordinator = coordinator

    async def page(self, request):
        return {"lecturers": self.lecturers.list_lecturers()}

    async def availability_page(self, request):
        email = request["signed_in_user"]["email"]
        slots_by_day = self.lecturers.availability(email)
        available_by_day = {}
        for day, slots in slots_by_day.items():
            times = [f"{slot['start']}–{slot['end']}" for slot in slots if slot["allowed"]]
            if times:
                available_by_day[day] = times
        return {
            "slots_by_day": slots_by_day,
            "available_by_day": available_by_day,
            "editing": request.query.get("view") == "edit",
            "notice": {
                "1": "Availability saved. The agents checked the timetable for changes.",
                "unchanged": "There were no availability changes to save.",
            }.get(request.query.get("saved")),
        }

    async def save_availability(self, request):
        email = request["signed_in_user"]["email"]
        form = await request.post()
        before = form.getall("was_available", [])
        after = form.getall("available", [])
        if any(not isinstance(slot, str) or not slot for slot in (*before, *after)):
            raise web.HTTPBadRequest()
        error = await self.coordinator.auto_schedule(
            "Lecturer availability updated",
            availability={"email": email, "before": before, "after": after}
        )
        if error == "AVAILABILITY_UNCHANGED":
            return web.HTTPSeeOther("/availability?saved=unchanged")
        if error:
            return {
                "slots_by_day": self.lecturers.availability(email),
                "editing": True,
                "error": {
                    "LECTURER_ACCOUNT_UNAVAILABLE": "Your lecturer account is unavailable.",
                    "TIME_SLOT_UNAVAILABLE": "One or more time slots changed. Review the list and try again.",
                }.get(error, "Your availability could not be saved. Try again."),
            }
        return web.HTTPSeeOther("/availability?saved=1")
