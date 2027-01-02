import os
from datetime import datetime
from zoneinfo import ZoneInfo


def local_now() -> datetime:
    """Поточний час у зоні закладу (TIMEZONE) без tzinfo.

    Так створені замовлення зберігаються й показуються однаково, яким би не був часовий пояс сервера."""
    return datetime.now(ZoneInfo(os.environ.get("TIMEZONE", "Europe/Kyiv"))).replace(tzinfo=None)
