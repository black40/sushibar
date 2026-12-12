import hashlib
import hmac
import os

from fastapi import Request

SECRET = os.environ["SECRET_KEY"]
PASSWORD = os.environ["ADMIN_PASSWORD"]
COOKIE = "admin_session"


class NotAdmin(Exception):
    pass


def token() -> str:
    return hmac.new(SECRET.encode(), b"admin", hashlib.sha256).hexdigest()


def require_admin(request: Request) -> None:
    if not hmac.compare_digest(request.cookies.get(COOKIE, ""), token()):
        raise NotAdmin
