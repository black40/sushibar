import time

from sqlalchemy import func, select

from .db import SessionLocal
from .models import Banner, Category, Dish

_cache = {"t": 0.0, "cats": [], "about": False}


def _refresh():
    """Категорії з опублікованими стравами й наявність блоку «Про нас» (для шапки). Кеш на 5 секунд."""
    if time.monotonic() - _cache["t"] > 5:
        with SessionLocal() as db:
            rows = db.execute(select(Category.id, Category.name)
                              .where(Category.dishes.any(Dish.published)).order_by(Category.position, Category.name)).all()
            about = db.scalar(select(func.count()).select_from(Banner)
                              .where(Banner.kind == "about", Banner.published)) > 0
        _cache.update(t=time.monotonic(), cats=[{"id": r.id, "name": r.name} for r in rows], about=about)


def nav_categories() -> list[dict]:
    _refresh()
    return _cache["cats"]


def has_about() -> bool:
    _refresh()
    return _cache["about"]
