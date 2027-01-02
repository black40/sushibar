from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from starlette.middleware.sessions import SessionMiddleware

from . import config, models  # noqa: F401
from .db import BASE, migrate
from .logsetup import setup_logging
from .routes_admin import public as admin_public
from .routes_admin import router as admin_router
from .routes_public import router as public_router

setup_logging()
migrate()
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(SessionMiddleware, secret_key=config.SECRET_KEY, https_only=config.HTTPS_ONLY,
                   same_site="lax", max_age=60 * 60 * 24 * 30)

CSP = ("default-src 'self'; style-src 'self' https://cdn.jsdelivr.net; img-src 'self' data:; "
       "form-action 'self'; base-uri 'self'; frame-ancestors 'none'")

PRIVATE_PREFIXES = ("/admin", "/cart", "/checkout", "/order", "/find-order", "/thanks")  # «/order» охоплює й «/orders»


@app.middleware("http")
async def security_headers(request, call_next):
    resp = await call_next(request)
    resp.headers.update({
        "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY",
        "Referrer-Policy": "same-origin", "Content-Security-Policy": CSP,
    })
    if request.url.path.startswith(PRIVATE_PREFIXES):
        resp.headers["Cache-Control"] = "no-store"  # сторінки з особистими даними не кешуємо
    if config.HTTPS_ONLY:
        resp.headers["Strict-Transport-Security"] = "max-age=31536000"
    return resp


app.mount("/static", StaticFiles(directory=BASE / "static"), name="static")
app.include_router(admin_public)
app.include_router(admin_router)
app.include_router(public_router)
