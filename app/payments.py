"""Способи оплати. Щоб увімкнути онлайн-оплату пізніше, змініть "enabled" на True й підключіть платіжний сервіс."""

PAYMENTS = {
    "cash": {"label": "Готівкою при отриманні", "short": "Готівка", "enabled": True},
    "card": {"label": "Карткою при отриманні", "short": "Картка кур'єру", "enabled": True},
    "online": {"label": "Онлайн-оплата", "short": "Онлайн", "enabled": False, "note": "тимчасово недоступна"},
}
DEFAULT = "cash"


def is_available(code: str) -> bool:
    return bool(PAYMENTS.get(code, {}).get("enabled"))


def label(code: str) -> str:
    return PAYMENTS.get(code, {}).get("label", code)


def short(code: str) -> str:
    return PAYMENTS.get(code, {}).get("short", code)
