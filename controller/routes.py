from controller.auth import AuthController
from services.auth import AuthService

LOGIN_TEMPLATE = "timetabling_login.html"
USERS_TEMPLATE = "timetabling_users.html"


def register_web_routes(web_app, auth: AuthService) -> None:
    controller = AuthController(auth)
    web_app.app.middlewares.append(controller.protect_browser_routes)
    web_app.add_get("/login", controller.login_page, LOGIN_TEMPLATE)
    web_app.add_post("/login", controller.sign_in, LOGIN_TEMPLATE)
    web_app.add_get("/dashboard", controller.dashboard, "timetabling_dashboard.html")
    web_app.add_get("/users", controller.users_page, USERS_TEMPLATE)
    web_app.add_post("/users", controller.create_user, USERS_TEMPLATE)
    web_app.add_post("/logout", controller.sign_out, None, raw=True)
