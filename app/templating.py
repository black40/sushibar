from fastapi import Request
from fastapi.templating import Jinja2Templates

from . import config
from . import hours as hrs, menu, payments, settings
from .cart import get_cart
from .db import BASE
from .security import csrf_token

templates = Jinja2Templates(directory=BASE / "app" / "templates")
templates.env.filters["price"] = lambda v: f"{v:g} грн"
templates.env.filters["pay_label"] = payments.label
templates.env.filters["pay_short"] = payments.short
templates.env.globals.update(csrf=csrf_token, config=config)


def asset(name: str) -> str:
    """Адреса статичного файлу з версією за часом зміни: після правки браузер бере свіжий файл, а не кеш."""
    return f"/static/{name}?v={int((BASE / 'static' / name).stat().st_mtime)}"


templates.env.globals["asset"] = asset


def render(request: Request, name: str, status: int = 200, **ctx):
    ctx.setdefault("cart_count", sum(get_cart(request).values()))
    ctx.setdefault("has_orders", bool(request.session.get("orders")))
    ctx.setdefault("nav_cats", menu.nav_categories())
    ctx.setdefault("has_about", menu.has_about())
    cfg = settings.load()
    ctx.setdefault("cfg", cfg)
    ctx.setdefault("seller", cfg["seller"])
    ctx.setdefault("closed_msg", settings.closed_message(cfg))
    ctx.setdefault("hours_lines", hrs.lines(cfg["hours"]))
    return templates.TemplateResponse(request, name, ctx, status_code=status)
