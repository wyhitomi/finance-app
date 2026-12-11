"""CSRF defence: state-changing requests carrying the session cookie must come from our
own origin. (Cookies are also SameSite=Strict; this is defence in depth.)"""

import json

from starlette.types import ASGIApp, Receive, Scope, Send

from app.i18n import negotiate_locale, translate

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


class OriginCheckMiddleware:
    def __init__(self, app: ASGIApp, allowed_origin: str, cookie_name: str) -> None:
        self.app = app
        self.allowed_origin = allowed_origin.rstrip("/")
        self.cookie_name = cookie_name.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] not in SAFE_METHODS:
            headers = dict(scope["headers"])
            origin = headers.get(b"origin", b"").decode().rstrip("/")
            uses_cookie = self.cookie_name in headers.get(b"cookie", b"")
            uses_bearer = headers.get(b"authorization", b"").lower().startswith(b"bearer ")
            if (uses_cookie or not uses_bearer) and origin != self.allowed_origin:
                locale = negotiate_locale(headers.get(b"accept-language", b"").decode() or None)
                await _reject(send, translate("auth.forbidden_origin", locale))
                return
        await self.app(scope, receive, send)


async def _reject(send: Send, message: str) -> None:
    body = json.dumps({"error": {"code": "auth.forbidden_origin", "message": message}}).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 403,
            "headers": [(b"content-type", b"application/json")],
        }
    )
    await send({"type": "http.response.body", "body": body})
