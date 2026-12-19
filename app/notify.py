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
        urllib.request.urlopen(f"https://api.telegram.org/bot{config.TELEGRAM_TOKEN}/sendMessage", data, timeout=5)
    except Exception:
        log.exception("Telegram notify failed")
