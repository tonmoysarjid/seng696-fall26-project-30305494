from controller.agents import AgentsController
from controller.auth import AuthController
from controller.dashboard import DashboardController
from services.auth import AuthService

LOGIN_TEMPLATE = "timetabling_login.html"
USERS_TEMPLATE = "timetabling_users.html"


def register_web_routes(web_app, auth: AuthService, timetable, coordinator, agents) -> None:
    controller = AuthController(auth)
    agent_directory = AgentsController(agents, timetable)
    dashboard = DashboardController(timetable, coordinator, agent_directory)
    web_app.app.middlewares.append(controller.protect_browser_routes)
    web_app.add_get("/", agent_directory.cover, "timetabling_home.html")
    web_app.add_get("/login", controller.login_page, LOGIN_TEMPLATE)
    web_app.add_post("/login", controller.sign_in, LOGIN_TEMPLATE)
    web_app.add_get("/dashboard", dashboard.page, "timetabling_dashboard.html")
    web_app.add_post("/dashboard", dashboard.update, "timetabling_dashboard.html")
    web_app.add_get("/dashboard/agents", dashboard.agents, None)
    web_app.add_get("/agents", agent_directory.page, "timetabling_agents.html")
    web_app.add_get("/agents/", agent_directory.page, "timetabling_agents.html")
    web_app.add_get("/agents/activity", agent_directory.activity, None)
    web_app.add_get("/users", controller.users_page, USERS_TEMPLATE)
    web_app.add_post("/users", controller.create_user, USERS_TEMPLATE)
    web_app.add_post("/logout", controller.sign_out, None, raw=True)
