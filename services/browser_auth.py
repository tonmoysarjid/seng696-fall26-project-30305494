import asyncio

from aiohttp import web

from services.auth import AuthService, CREATABLE_ROLES, SESSION_SECONDS

SESSION_COOKIE = "timetabling_session"
LOGIN_TEMPLATE = "timetabling_login.html"
USERS_TEMPLATE = "timetabling_users.html"


def register_browser_routes(web_app, auth: AuthService) -> None:
    @web.middleware
    async def protect_browser_routes(request, handler):
        if request.method == "POST":
            expected_origin = f"{request.scheme}://{request.host}"
            if request.headers.get("Origin") != expected_origin:
                raise web.HTTPForbidden()

        spade_route = request.path == "/spade" or request.path.startswith("/spade/")
        superadmin_route = spade_route or request.path == "/users"
        if request.path == "/dashboard" or superadmin_route:
            token = request.cookies.get(SESSION_COOKIE)
            user = await asyncio.to_thread(auth.session_user, token) if token else None
            if user is None:
                return web.HTTPSeeOther("/login")
            if superadmin_route and user["role"] != "SUPERADMIN":
                raise web.HTTPForbidden()
            # SPADE includes management actions implemented as GET routes.
            spade_management_action = (
                request.path == "/spade/stop/now/"
                or request.path.startswith("/spade/agent/unsubscribe/")
                or request.path.endswith("/kill/")
            )
            if spade_route and spade_management_action:
                if request.headers.get("Sec-Fetch-Site") != "same-origin":
                    raise web.HTTPForbidden()
            request["signed_in_user"] = user

        response = await handler(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    async def login_page(request):
        return {}

    async def sign_in(request):
        form = await request.post()
        username = form.get("username")
        password = form.get("password")
        if isinstance(username, str) and isinstance(password, str):
            token = await asyncio.to_thread(
                auth.sign_in, username.strip(), password, request.cookies.get(SESSION_COOKIE)
            )
            if token:
                response = web.HTTPSeeOther("/dashboard")
                response.set_cookie(
                    SESSION_COOKIE,
                    token,
                    max_age=SESSION_SECONDS,
                    httponly=True,
                    samesite="Strict",
                    secure=request.secure,
                    path="/",
                )
                return response
        return {"error": "The username or password is incorrect."}

    async def dashboard(request):
        return {"user": request["signed_in_user"]}

    async def users_page(request):
        return {"roles": CREATABLE_ROLES, "created": request.query.get("created") == "1"}

    async def create_user(request):
        form = await request.post()
        username = form.get("username")
        password = form.get("password")
        role = form.get("role")
        if not all(isinstance(value, str) for value in (username, password, role)):
            return {"roles": CREATABLE_ROLES, "error": "Complete all fields."}

        username = username.strip()
        error = await asyncio.to_thread(auth.create_user, username, password, role)
        if error:
            return {"roles": CREATABLE_ROLES, "username": username, "role": role, "error": error}
        return web.HTTPSeeOther("/users?created=1")

    async def sign_out(request):
        token = request.cookies.get(SESSION_COOKIE)
        if token:
            await asyncio.to_thread(auth.sign_out, token)
        response = web.HTTPSeeOther("/login")
        response.del_cookie(SESSION_COOKIE, path="/")
        return response

    web_app.app.middlewares.append(protect_browser_routes)
    web_app.add_get("/login", login_page, LOGIN_TEMPLATE)
    web_app.add_post("/login", sign_in, LOGIN_TEMPLATE)
    web_app.add_get("/dashboard", dashboard, "timetabling_dashboard.html")
    web_app.add_get("/users", users_page, USERS_TEMPLATE)
    web_app.add_post("/users", create_user, USERS_TEMPLATE)
    web_app.add_post("/logout", sign_out, None, raw=True)
