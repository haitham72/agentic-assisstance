"""Closed-demo gate, on only when ACCESS_CODE is set: a private link `/?k=<code>` sets a cookie; without it every
page, file and API route answers 401. /api/health stays open and says only that the server is up."""
import hashlib
import hmac

from fastapi.responses import HTMLResponse, JSONResponse, PlainTextResponse, RedirectResponse

from app import limits, settings

COOKIE = "pa_demo"
MESSAGE = "This is a private demo"
ROBOTS = "User-agent: *\nDisallow: /\n"
_PAGE = ('<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
         '<meta name="robots" content="noindex"><title>Private demo</title>'
         f'<p style="font:16px system-ui;text-align:center;margin-top:40vh">{MESSAGE}</p>')


def _token(code):
    return hmac.new(code.encode(), b"people-assistance", hashlib.sha256).hexdigest()


def _same(a, b):
    return hmac.compare_digest(a.encode(), b.encode())


def check(request, visitor):
    """A response that ends the request here, or None to let it through."""
    path = request.url.path
    if path == "/robots.txt":
        return PlainTextResponse(ROBOTS)
    code = settings.get("ACCESS_CODE")
    if not code or _same(request.cookies.get(COOKIE, ""), _token(code)):
        return None
    if path == "/api/health":
        return JSONResponse({"ok": True})
    offered = request.query_params.get("k")
    if path == "/" and offered:
        if not limits.allow(f"code:{visitor}"):
            return JSONResponse(status_code=429, content={"status": "error", "message": limits.RATE_MESSAGE})
        if _same(offered, code):
            out = RedirectResponse("/", status_code=303)          # drops the code from the address bar
            out.set_cookie(COOKIE, _token(code), max_age=30 * 86400, httponly=True, secure=True, samesite="lax")
            return out
    if path.startswith("/api/"):
        return JSONResponse(status_code=401, content={"status": "error", "message": MESSAGE})
    return HTMLResponse(_PAGE, status_code=401)
