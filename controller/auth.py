import asyncio

from aiohttp import web

from services.auth import AuthService, CREATABLE_ROLES, SESSION_SECONDS, can_reset_password

SESSION_COOKIE = "timetabling_session"


class AuthController:
    def __init__(self, auth: AuthService, coordinator):
        self.auth = auth
        self.coordinator = coordinator

    @web.middleware
    async def protect_browser_routes(self, request, handler):
        if request.method == "POST":
            expected_origin = f"{request.scheme}://{request.host}"
            if request.headers.get("Origin") != expected_origin:
                raise web.HTTPForbidden()

        spade_route = request.path == "/spade" or request.path.startswith("/spade/")
        users_route = request.path == "/users" or request.path.startswith("/users/")
        configuration_route = request.path in {
            "/timeslots", "/configure", "/courses", "/rooms", "/cohorts", "/lecturers", "/lecturers/availability",
            "/lecturers/availability/",
        }
        availability_route = request.path == "/availability"
        superadmin_route = spade_route or request.path in {"/agents", "/agents/", "/agents/activity"}
        if request.path in {"/dashboard", "/dashboard/agents", "/dashboard/activity", "/account/password"} or superadmin_route or users_route or configuration_route or availability_route:
            token = request.cookies.get(SESSION_COOKIE)
            user = await asyncio.to_thread(self.auth.session_user, token) if token else None
            if user is None:
                return web.HTTPSeeOther("/login")
            if superadmin_route and user["role"] != "SUPERADMIN":
                raise web.HTTPForbidden()
            if (users_route or configuration_route) and user["role"] not in {"ADMIN", "SUPERADMIN"}:
                raise web.HTTPForbidden()
            if availability_route and user["role"] != "LECTURER":
                raise web.HTTPForbidden()
            if request.path in {"/spade", "/spade/"}:
                return web.HTTPSeeOther("/agents")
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

    async def login_page(self, request):
        return {}

    async def sign_in(self, request):
        form = await request.post()
        username = form.get("username")
        password = form.get("password")
        if isinstance(username, str) and isinstance(password, str):
            token = await asyncio.to_thread(
                self.auth.sign_in, username.strip(), password, request.cookies.get(SESSION_COOKIE)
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

    async def users_page(self, request):
        if request.query.get("view") == "create":
            return await self.new_user_page(request)
        actor = request["signed_in_user"]
        users = await asyncio.to_thread(self.auth.list_users, actor["role"])
        return {
            "users": [
                {**account, "can_manage": actor["role"] == "SUPERADMIN" or can_reset_password(actor, account)}
                for account in users
            ],
            "created": request.query.get("created") == "1",
            "updated": request.query.get("updated") == "1",
        }

    async def new_user_page(self, request):
        self.require_superadmin(request)
        return {"roles": CREATABLE_ROLES}

    @staticmethod
    def require_superadmin(request):
        if request["signed_in_user"]["role"] != "SUPERADMIN":
            raise web.HTTPForbidden()

    async def edit_user_page(self, request):
        account = await asyncio.to_thread(self.auth.get_user, request.match_info["user_id"])
        if account is None:
            raise web.HTTPNotFound()
        actor = request["signed_in_user"]
        can_edit_profile = actor["role"] == "SUPERADMIN"
        can_reset = can_reset_password(actor, account)
        if not can_edit_profile and not can_reset:
            raise web.HTTPForbidden()
        return {
            "account": dict(account), "can_edit_profile": can_edit_profile,
            "can_reset": can_reset, "password_reset": request.query.get("password_reset") == "1",
        }

    async def update_user(self, request):
        self.require_superadmin(request)
        context = await self.edit_user_page(request)
        form = await request.post()
        full_name = form.get("full_name")
        status = form.get("status")
        if not isinstance(full_name, str) or status not in ("active", "inactive"):
            return {**context, "error": "Enter a name or leave it blank, and choose a status."}
        active = status == "active"
        error = await asyncio.to_thread(self.auth.update_user, request.match_info["user_id"], full_name, active)
        if error:
            account = {**context["account"], "full_name": full_name, "active": active}
            return {**context, "account": account, "error": error}
        if context["account"]["role"] == "LECTURER" and active != bool(context["account"]["active"]):
            await self.coordinator.auto_schedule("Lecturer account status changed")
        return web.HTTPSeeOther("/users?updated=1")

    async def reset_user_password(self, request):
        context = await self.edit_user_page(request)
        if not context["can_reset"]:
            raise web.HTTPForbidden()
        context["password_reset"] = False
        form = await request.post()
        new = form.get("new_password")
        confirmation = form.get("confirm_password")
        if not all(isinstance(value, str) and value for value in (new, confirmation)):
            return {**context, "reset_error": "Enter and confirm the new password."}
        if new != confirmation:
            return {**context, "reset_error": "The new passwords do not match."}
        user_id = request.match_info["user_id"]
        try:
            error = await asyncio.to_thread(self.auth.reset_password, request.cookies[SESSION_COOKIE], user_id, new)
        except PermissionError:
            raise web.HTTPForbidden() from None
        if error:
            return {**context, "reset_error": error}
        return web.HTTPSeeOther(f"/users/{user_id}/edit?password_reset=1")

    async def create_user(self, request):
        self.require_superadmin(request)
        form = await request.post()
        username = form.get("username")
        password = form.get("password")
        confirmation = form.get("confirm_password")
        role = form.get("role")
        full_name = form.get("full_name", "")
        if not all(isinstance(value, str) for value in (username, password, role, full_name)):
            return {"roles": CREATABLE_ROLES, "error": "Complete all fields."}

        username = username.strip()
        context = {"roles": CREATABLE_ROLES, "username": username, "role": role, "full_name": full_name.strip()}
        if not isinstance(confirmation, str) or not confirmation:
            return {**context, "error": "Confirm the initial password."}
        if password != confirmation:
            return {**context, "error": "The passwords do not match."}
        error = await asyncio.to_thread(self.auth.create_user, username, password, role, context["full_name"])
        if error:
            return {**context, "error": error}
        return web.HTTPSeeOther("/users?created=1")

    async def password_page(self, request):
        return {"updated": request.query.get("updated") == "1"}

    async def change_password(self, request):
        form = await request.post()
        current = form.get("current_password")
        new = form.get("new_password")
        confirmation = form.get("confirm_password")
        if not all(isinstance(value, str) and value for value in (current, new, confirmation)):
            return {"error": "Complete all three password fields."}
        if new != confirmation:
            return {"error": "The new passwords do not match."}
        error = await asyncio.to_thread(self.auth.change_password, request.cookies[SESSION_COOKIE], current, new)
        if error:
            return {"error": error}
        return web.HTTPSeeOther("/account/password?updated=1")

    async def sign_out(self, request):
        token = request.cookies.get(SESSION_COOKIE)
        if token:
            await asyncio.to_thread(self.auth.sign_out, token)
        response = web.HTTPSeeOther("/login")
        response.del_cookie(SESSION_COOKIE, path="/")
        return response
