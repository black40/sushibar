from fastapi import Request
from fastapi.templating import Jinja2Templates

from . import config
from . import hours as hrs, settings
from .cart import get_cart
from .db import BASE
from .security import csrf_token

templates = Jinja2Templates(directory=BASE / "app" / "templates")
templates.env.filters["price"] = lambda v: f"{v:g} zł"
templates.env.globals.update(csrf=csrf_token, config=config)


def render(request: Request, name: str, status: int = 200, **ctx):
    ctx.setdefault("cart_count", sum(get_cart(request).values()))
    ctx.setdefault("has_orders", bool(request.session.get("orders")))
    cfg = settings.load()
    ctx.setdefault("closed_msg", settings.closed_message(cfg))
    ctx.setdefault("hours_lines", hrs.lines(cfg["hours"]))
    return templates.TemplateResponse(request, name, ctx, status_code=status)
