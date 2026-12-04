import re
from urllib.parse import urlencode

from aiohttp import web

from services.time_slots import DAYS, SLOT_MINUTES, SlotChange, WeeklySlotGeneration, format_slot_time

WEEKDAYS = tuple(str(day) for day in range(1, len(DAYS) + 1))


def parse_slot_time(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}", value):
        return None
    hours, minutes = map(int, value.split(":"))
    if minutes >= 60 or hours > 23:
        return None
    return hours * 60 + minutes


class ConfigurationController:
    def __init__(self, database, coordinator, agent_directory=None):
        self.database = database
        self.coordinator = coordinator
        self.agent_directory = agent_directory

    async def page(self, request):
        action = request.query.get("mode", "generate")
        if action not in {"generate", "edit", "delete"}:
            raise web.HTTPBadRequest()
        context = self.context(action, request.query.get("slot", ""), notice=request.query.get("saved"))
        if action == "generate" and "days" in request.query:
            context["selected_days"] = [day for day in request.query["days"].split(",") if day in WEEKDAYS]
            for field in ("start", "end"):
                value = request.query.get(field)
                if value == "" or parse_slot_time(value) is not None:
                    context[field] = value
        return context

    async def update(self, request):
        form = await request.post()
        action = form.get("action")
        slot_id = form.get("slot_id", "")
        if action not in ("generate", "add", "edit", "delete") or not isinstance(slot_id, str):
            raise web.HTTPBadRequest()
        if action in ("generate", "add"):
            slot_id = ""
        context = self.context("generate" if action == "add" else action, slot_id)

        if action == "generate":
            start, end = form.get("start"), form.get("end")
            selected_days = form.getall("weekdays", [])
            context.update(start=start, end=end, selected_days=selected_days)
            if not selected_days or any(day not in WEEKDAYS for day in selected_days):
                return {**context, "error": "Select at least one weekday."}
            start_minute = parse_slot_time(start)
            end_minute = parse_slot_time(end)
            if start_minute and end_minute == 0:
                end_minute = 1440
            if start_minute is None or end_minute is None or start_minute >= end_minute:
                return {**context, "error": "Choose an end time after the start time."}
            if (end_minute - start_minute) % SLOT_MINUTES:
                return {**context, "error": "Choose a range that splits into full one-hour slots."}
            change = WeeklySlotGeneration(
                tuple(sorted({int(day) for day in selected_days})), start_minute, end_minute,
            )
        elif action == "delete":
            change = SlotChange(action, slot_id)
        else:
            weekday, start = form.get("weekday"), form.get("start")
            start_minute = parse_slot_time(start)
            if weekday not in WEEKDAYS or start_minute is None:
                return {**context, "error": "Choose a weekday and enter a valid start time."}
            context.update(weekday=int(weekday), start=start, selected_days=[weekday])
            if start_minute + SLOT_MINUTES > 1440:
                return {**context, "error": "Choose a start time from 00:00 through 23:00."}
            change = SlotChange(action, slot_id, int(weekday), start_minute)

        trigger = {
            "generate": "Weekly timeslots regenerated",
            "add": "Timeslot added",
            "edit": "Timeslot updated",
            "delete": "Timeslot deleted",
        }[action]
        error = await self.coordinator.auto_schedule(trigger, slot_change=change)
        if error:
            return {**context, "error": error}
        params = {"saved": action}
        if action == "generate":
            params.update(days=",".join(selected_days), start=start, end=end)
        return web.HTTPSeeOther("/timeslots?" + urlencode(params))

    def context(self, action, slot_id, notice=None):
        slots_by_day = {day: [] for day in DAYS}
        selected = None
        for row in self.database.query(
            "SELECT id, weekday, start_minute, end_minute FROM slots WHERE enabled = 1 ORDER BY weekday, start_minute"
        ):
            day = DAYS[row["weekday"] - 1]
            slot = dict(row, day=day, start=format_slot_time(row["start_minute"]), end=format_slot_time(row["end_minute"]))
            slots_by_day[day].append(slot)
            if slot["id"] == slot_id:
                selected = slot
        if action in {"edit", "delete"} and selected is None:
            raise web.HTTPNotFound()
        return {
            "slots_by_day": slots_by_day, "days": DAYS, "action": action, "selected": selected,
            "agent_overview": self.agent_directory.overview() if self.agent_directory else [],
            "scheduling_run_id": self.coordinator.workflow["run_id"],
            "weekday": selected["weekday"] if selected else 1,
            "start": selected["start"] if selected else "09:00",
            "end": "10:00", "selected_days": WEEKDAYS,
            "notice": {
                "generate": "Slots for the selected weekdays were updated.", "add": "Time slot added.",
                "edit": "Time slot updated.", "delete": "Time slot deleted.",
            }.get(notice),
        }
