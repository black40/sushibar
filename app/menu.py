import time

from sqlalchemy import select

from .db import SessionLocal
from .models import Category, Dish

_cache = {"t": 0.0, "v": []}


def nav_categories() -> list[dict]:
    """Категорії, у яких є хоч одна опублікована страва (для шапки). Кеш на 5 секунд."""
    if time.monotonic() - _cache["t"] > 5:
        with SessionLocal() as db:
            rows = db.execute(select(Category.id, Category.name)
                              .where(Category.dishes.any(Dish.published)).order_by(Category.name)).all()
        _cache.update(t=time.monotonic(), v=[{"id": r.id, "name": r.name} for r in rows])
    return _cache["v"]
