from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config, models  # noqa: F401
from .db import BASE, migrate
from .routes_admin import public as admin_public
from .routes_admin import router as admin_router
from .routes_public import router as public_router

import logging
from logging.handlers import RotatingFileHandler

(BASE / "logs").mkdir(exist_ok=True)
_file = RotatingFileHandler(BASE / "logs" / "sushibar.log", maxBytes=1_000_000, backupCount=5, encoding="utf-8")
_file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
log = logging.getLogger("sushibar")
log.setLevel(logging.INFO)
log.addHandler(_file)
log.addHandler(logging.StreamHandler())  # щоб помилки й надалі бачити в терміналі

migrate()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, https_only=config.HTTPS_ONLY,
                   same_site="lax", max_age=60 * 60 * 24 * 30)

CSP = ("default-src 'self'; style-src 'self' https://cdn.jsdelivr.net; img-src 'self' data:; "
       "form-action 'self'; base-uri 'self'; frame-ancestors 'none'")


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.update({
        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
        "Referrer-Policy": "same-origin", "Content-Security-Policy": CSP,
    })
    if config.HTTPS_ONLY:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    return resp


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.include_router(admin_public)
app.include_router(admin_router)
app.include_router(public_router)
