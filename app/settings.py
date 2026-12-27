import json
import math
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from . import config, hours as hrs
from .db import SessionLocal
from .models import Setting

_cache = {"t": 0.0, "v": None}


def _num(x) -> float:
    try:
        value = float(str(x).replace(",", "."))
    except ValueError:
        return 0.0
    return value if math.isfinite(value) and value > 0 else 0.0  # «inf» і «nan» не пропускаємо


def load() -> dict:
    """Налаштування з бази, із кешем на 10 секунд (щоб не ходити в базу на кожен запит)."""
    if _cache["v"] is None or time.monotonic() - _cache["t"] > 10:
        with SessionLocal() as db:
            raw = {s.key: s.value for s in db.scalars(select(Setting))}
        try:
            hours = json.loads(raw.get("hours") or "{}")
        except ValueError:
            hours = {}
        _cache.update(t=time.monotonic(), v={
            "min_order": _num(raw.get("min_order")), "delivery_fee": _num(raw.get("delivery_fee")),
            "free_from": _num(raw.get("free_from")), "hours": hours,
            "seller": {"name": raw.get("seller_name", ""), "tax_id": raw.get("seller_tax_id", ""),
                       "address": raw.get("seller_address", ""), "email": raw.get("seller_email", "")},
            "retention": raw.get("retention") or "3 роки"})
    return _cache["v"]


def invalidate():
    _cache["v"] = None


def save(db, values: dict):
    for key, value in values.items():
        row = db.get(Setting, key) or Setting(key=key)
        row.value = value
        db.add(row)
    db.commit()
    invalidate()


def now() -> datetime:
    return datetime.now(ZoneInfo(config.TIMEZONE))


def closed_message(cfg: dict) -> str | None:
    return hrs.closed_message(cfg["hours"], now())


def delivery_cost(cfg: dict, subtotal: float) -> float:
    if cfg["delivery_fee"] <= 0 or (cfg["free_from"] > 0 and subtotal >= cfg["free_from"]):
        return 0.0
    return cfg["delivery_fee"]


def order_blocker(cfg: dict, subtotal: float, delivery: bool = True) -> str | None:
    """Причина, чому зараз не можна оформити замовлення (або None)."""
    msg = closed_message(cfg)
    if msg:
        return f"{msg} Оформити замовлення можна, коли ми відкриємося."
    if delivery and cfg["min_order"] and subtotal < cfg["min_order"]:
        return (f"Мінімальна сума замовлення на доставку — {cfg['min_order']:g} грн. "
                f"Додайте ще на {cfg['min_order'] - subtotal:g} грн або оберіть самовивіз.")
    return None
