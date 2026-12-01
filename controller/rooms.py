import re
from functools import partial

from aiohttp import web


class RoomsController:
    def __init__(self, rooms, coordinator):
        self.rooms = rooms
        self.coordinator = coordinator

    async def page(self, request):
        if request.query.get("view") == "edit":
            return self.edit_context(request.query.get("id", ""))
        if request.query.get("view") == "create":
            return {"creating": True, "equipment": self.rooms.equipment_options()}
        return {
            "rooms": self.rooms.list_rooms(), "created": request.query.get("created") == "1",
            "updated": request.query.get("updated") == "1",
        }

    def edit_context(self, code):
        room = self.rooms.get_room(code)
        if room is None:
            raise web.HTTPNotFound()
        return {"editing": True, **room, "equipment": self.rooms.equipment_options()}

    async def save(self, request):
        form = await request.post()
        fields = {key: form.get(key, "") for key in ("code", "name", "capacity")}
        selected = form.getall("equipment", [])
        edit_id = form.get("edit_id", "")
        if not isinstance(edit_id, str):
            raise web.HTTPBadRequest()
        context = self.edit_context(edit_id) if edit_id else {"creating": True, "equipment": self.rooms.equipment_options()}
        if edit_id:
            fields["code"] = edit_id
        if not all(isinstance(value, str) for value in (*fields.values(), *selected)):
            return {**context, "error": "Complete the room fields."}
        context.update(fields, selected=selected)
        if not re.fullmatch(r"[0-9]{1,19}", fields["capacity"]):
            return {**context, "error": "Enter a positive room capacity."}
        fields.update(capacity=int(fields["capacity"]), equipment=selected)
        trigger = f"{fields['name']} added"
        if edit_id:
            status = form.get("operational")
            if status not in ("0", "1"):
                return {**context, "error": "Choose whether the room is open or closed."}
            outcome = "updated"
            if context["operational"] != int(status):
                outcome = "reopened" if status == "1" else "closed"
            trigger = f"{fields['name']} {outcome}"
            context["operational"] = int(status)
            change = partial(self.rooms.update_room, **fields, operational=int(status))
        else:
            def change(db):
                return self.rooms.create_room(**fields, connection=db)
        error = await self.coordinator.auto_schedule(trigger, configuration_change=change)
        if error:
            return {**context, "error": error}
        return web.HTTPSeeOther("/rooms?updated=1" if edit_id else "/rooms?created=1")
