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
            lecturers = self.lecturers.list_lecturers()
            slots = self.lecturers.enabled_slots()
            search = request.query.get("q", "").strip()
            requested_slot = request.query.get("slot", "")
            slot = next((item for item in slots if item["id"] == requested_slot), None)
            return {
                "managed": True,
                "has_lecturers": bool(lecturers),
                "lecturers": [
                    person for person in lecturers
                    if (search.casefold() in person["name"].casefold() or search.casefold() in person["email"].casefold())
                    and (slot is None or slot["id"] in person["free_slot_ids"])
                ],
                "availability_search": search,
                "availability_slots": slots,
                "selected_slot": slot,
                "slot_not_found": bool(requested_slot and slot is None),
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
        slots = [slot for day in slots_by_day.values() for slot in day]
        saved = request.query.get("saved")
        run_id = request.query.get("run")
        return {
            "slots_by_day": slots_by_day,
            "can_clear": not managed and any(slot["allowed"] for slot in slots),
            "free_count": sum(1 for slot in slots if lecturer["active"] and slot["allowed"] and not slot["has_class"]),
            "booked_count": sum(slot["has_class"] for slot in slots),
            "unavailable_count": sum(
                1 for slot in slots if not slot["has_class"] and (not lecturer["active"] or not slot["allowed"])
            ),
            "managed": managed,
            "lecturer": lecturer,
            "availability_url": f"{path}?{urlencode(query)}" if query else path,
            "edit_url": f"{path}?{urlencode({**query, 'view': 'edit'})}",
            "timetable_url": f"/dashboard?{urlencode({'lecturer': lecturer['id']})}#timetable" if managed else "/dashboard#timetable",
            "editing": lecturer["active"] and (request.query.get("view") == "edit" or bool(error)),
            "error": error,
            "availability_saved": saved == "1",
            "availability_changes": (
                self.lecturers.availability_changes(lecturer["id"], run_id)
                if not error and saved in {"1", "released", "cleared"} and run_id else None
            ),
            "notice": {
                "1": "Availability saved. The agents checked the timetable for changes.",
                "cleared": "The Lecturer Agent cleared your weekly availability. The Coordinator checked affected classes.",
                "released": "The Lecturer Agent marked the slot unavailable. The Coordinator checked any class booked there.",
                "unchanged": "There were no availability changes to save.",
            }.get(saved),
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
        clear = form.get("action") == "clear"
        release = form.get("action") == "release"
        if (clear or release) and managed:
            raise web.HTTPForbidden()
        before = form.getall("was_available", [])
        after = form.getall("available", [])
        if release:
            before, after = [form.get("slot_id")], []
        if any(not isinstance(slot, str) or not slot for slot in (*before, *after)):
            raise web.HTTPBadRequest()
        change = {"clear": True} if clear else {"before": before, "after": after}
        trigger = "Lecturer availability cleared" if clear else "Lecturer slot released" if release else "Lecturer availability updated"
        error = await self.coordinator.auto_schedule(
            f"{lecturer['name']} availability updated" if managed else trigger,
            availability={"lecturer_id": lecturer["id"], **change},
        )
        if error and error != "AVAILABILITY_UNCHANGED":
            message = {
                "LECTURER_ACCOUNT_UNAVAILABLE": "The lecturer account is unavailable.",
                "TIME_SLOT_UNAVAILABLE": "One or more time slots changed. Review the list and try again.",
            }.get(error, "Availability could not be saved. Try again.")
            return self.availability_context(request, lecturer, managed=managed, error=message)
        saved = "unchanged" if error else "cleared" if clear else "released" if release else "1"
        query = {"id": lecturer["id"], "saved": saved} if managed else {"saved": saved}
        if not error and self.coordinator.workflow["epoch_id"] is not None:
            query["run"] = self.coordinator.workflow["epoch_id"]
        path = "/lecturers/availability" if managed else "/availability"
        return web.HTTPSeeOther(f"{path}?{urlencode(query)}")
