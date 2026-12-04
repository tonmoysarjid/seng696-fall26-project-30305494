from controller.agents import AgentsController
from controller.auth import AuthController
from controller.cohorts import CohortsController
from controller.configuration import ConfigurationController
from controller.courses import CoursesController
from controller.dashboard import DashboardController
from controller.lecturers import LecturersController
from controller.rooms import RoomsController
from services.auth import AuthService
from services.cohorts import CohortService
from services.courses import CourseService
from services.lecturers import LecturerService
from services.rooms import RoomService

LOGIN_TEMPLATE = "timetabling_login.html"
USERS_TEMPLATE = "timetabling_users.html"
USER_FORM_TEMPLATE = "timetabling_user_form.html"


def register_web_routes(web_app, auth: AuthService, timetable, coordinator, agents) -> None:
    controller = AuthController(auth, coordinator)
    agent_directory = AgentsController(agents, timetable)
    dashboard = DashboardController(timetable, coordinator, agent_directory)
    configuration = ConfigurationController(timetable.database, coordinator, agent_directory)
    courses = CoursesController(CourseService(timetable.database), coordinator)
    rooms = RoomsController(RoomService(timetable.database), coordinator)
    cohorts = CohortsController(CohortService(timetable.database), coordinator)
    lecturers = LecturersController(LecturerService(timetable.database), coordinator)
    web_app.app.middlewares.append(controller.protect_browser_routes)
    web_app.add_get("/", agent_directory.cover, "timetabling_home.html")
    web_app.add_get("/login", controller.login_page, LOGIN_TEMPLATE)
    web_app.add_post("/login", controller.sign_in, LOGIN_TEMPLATE)
    web_app.add_get("/dashboard", dashboard.page, "timetabling_dashboard.html")
    web_app.add_post("/dashboard", dashboard.update, "timetabling_dashboard.html")
    web_app.add_get("/dashboard/agents", dashboard.agents, None)
    web_app.add_get("/dashboard/activity", dashboard.activity, "dashboard_activity_feed.html")
    web_app.add_get("/courses", courses.page, "timetabling_courses.html")
    web_app.add_post("/courses", courses.save, "timetabling_courses.html")
    web_app.add_get("/rooms", rooms.page, "timetabling_rooms.html")
    web_app.add_post("/rooms", rooms.save, "timetabling_rooms.html")
    web_app.add_get("/cohorts", cohorts.page, "timetabling_cohorts.html")
    web_app.add_post("/cohorts", cohorts.save, "timetabling_cohorts.html")
    web_app.add_get("/lecturers", lecturers.page, "timetabling_lecturers.html")
    for path in ("/lecturers/availability", "/lecturers/availability/"):
        web_app.add_get(path, lecturers.managed_availability_page, "timetabling_availability.html")
        web_app.add_post(path, lecturers.save_managed_availability, "timetabling_availability.html")
    web_app.add_get("/availability", lecturers.availability_page, "timetabling_availability.html")
    web_app.add_post("/availability", lecturers.save_availability, "timetabling_availability.html")
    for path in ("/timeslots", "/configure"):
        web_app.add_get(path, configuration.page, "timetabling_timeslots.html")
        web_app.add_post(path, configuration.update, "timetabling_timeslots.html")
    web_app.add_get("/agents", agent_directory.page, "timetabling_agents.html")
    web_app.add_get("/agents/", agent_directory.page, "timetabling_agents.html")
    web_app.add_get("/agents/activity", agent_directory.activity, None)
    web_app.add_get("/users", controller.users_page, USERS_TEMPLATE)
    web_app.add_get("/users/new", controller.new_user_page, USER_FORM_TEMPLATE)
    web_app.add_post("/users/new", controller.create_user, USER_FORM_TEMPLATE)
    web_app.add_post("/users", controller.create_user, USER_FORM_TEMPLATE)
    web_app.add_get(r"/users/{user_id:[0-9]+}/edit", controller.edit_user_page, "timetabling_user_edit.html")
    web_app.add_post(r"/users/{user_id:[0-9]+}/edit", controller.update_user, "timetabling_user_edit.html")
    web_app.add_post(r"/users/{user_id:[0-9]+}/password", controller.reset_user_password, "timetabling_user_edit.html")
    web_app.add_get("/account/password", controller.password_page, "timetabling_password.html")
    web_app.add_post("/account/password", controller.change_password, "timetabling_password.html")
    web_app.add_post("/logout", controller.sign_out, None, raw=True)
