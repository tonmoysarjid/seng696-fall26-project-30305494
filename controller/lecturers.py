class LecturersController:
    def __init__(self, lecturers):
        self.lecturers = lecturers

    async def page(self, request):
        return {"lecturers": self.lecturers.list_lecturers()}
