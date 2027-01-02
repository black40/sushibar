import logging
import os
from logging.handlers import RotatingFileHandler

from .db import BASE


def setup_logging() -> logging.Logger:
    """Логер «sushibar»: вивід у термінал і (якщо не LOG_TO_FILE=0) файл logs/sushibar.log (до 5 файлів по 1 МБ)."""
    log = logging.getLogger("sushibar")
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    log.propagate = False
    handlers = [logging.StreamHandler()]
    if os.environ.get("LOG_TO_FILE", "1") != "0":  # тести вимикають файл, щоб не писати у ваш справжній журнал
        (BASE / "logs").mkdir(exist_ok=True)
        handlers.insert(0, RotatingFileHandler(BASE / "logs" / "sushibar.log", maxBytes=1_000_000,
                                               backupCount=5, encoding="utf-8"))
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    for h in handlers:
        h.setFormatter(fmt)
        log.addHandler(h)
    return log
