import logging
import urllib.parse
import urllib.request

from . import config

log = logging.getLogger("sushibar")


def notify(text: str):
    """Надсилає повідомлення в Telegram, якщо задано токен і чат. Помилки лише логуються."""
    if not (config.TELEGRAM_TOKEN and config.TELEGRAM_CHAT):
        return
    data = urllib.parse.urlencode({"chat_id": config.TELEGRAM_CHAT, "text": text}).encode()
    try:
        with urllib.request.urlopen(f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}/sendMessage", data, timeout=5):
            pass
    except Exception as e:  # у журнал лише тип помилки: повний текст чи traceback можуть містити адресу з токеном
        log.error("Telegram notify failed: %s %s", type(e).__name__, getattr(e, "code", ""))
