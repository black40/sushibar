import logging
import secrets
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request

from . import config

log = logging.getLogger("sushibar")


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = request.session["csrf"] = secrets.token_urlsafe(24)
    return token


async def csrf_form(request: Request):
    """Читає форму й перевіряє CSRF-токен. Усі POST-обробники починаються з цього."""
    form = await request.form()
    sent, real = str(form.get("csrf", "")), request.session.get("csrf", "")
    if not real or not secrets.compare_digest(sent, real):
        log.warning("csrf failed ip=%s path=%s", client_ip(request), request.url.path)
        raise HTTPException(403, "Невірний CSRF-токен. Оновіть сторінку.")
    return form


def require_admin(request: Request):
    started = request.session.get("admin_at", 0)
    if not request.session.get("admin") or time.time() - started > config.ADMIN_SESSION_HOURS * 3600:
        request.session.pop("admin", None)
        raise HTTPException(303, headers={"Location": "/admin/login"})


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "?"


def safe_next(value, default: str) -> str:
    v = str(value or "")
    return v if v.startswith("/") and not v.startswith("//") and "\\" not in v else default


class RateLimiter:
    """Простий ліміт у пам'яті процесу: не більше `limit` запитів за `window` секунд з однієї IP."""

    def __init__(self, limit: int, window: int, name: str = "limiter"):
        self.limit, self.window, self.name, self.hits = limit, window, name, defaultdict(deque)

    def check(self, key: str):
        now, q = time.monotonic(), self.hits[key]
        while q and now - q[0] > self.window:
            q.popleft()
        if len(q) >= self.limit:
            log.warning("rate limit %s exceeded ip=%s", self.name, key)
            raise HTTPException(429, "Забагато спроб. Спробуйте пізніше.")
        q.append(now)
