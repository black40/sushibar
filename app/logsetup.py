import logging
from logging.handlers import RotatingFileHandler

from .db import BASE


def setup_logging() -> logging.Logger:
    """Логер «sushibar»: файл logs/sushibar.log (до 5 файлів по 1 МБ) і вивід у термінал."""
    log = logging.getLogger("sushibar")
    if log.handlers:
        return log
    log.setLevel(logging.INFO)
    log.propagate = False
    (BASE / "logs").mkdir(exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s")
    file_handler = RotatingFileHandler(BASE / "logs" / "sushibar.log", maxBytes=1_000_000,
                                       backupCount=5, encoding="utf-8")
    for h in (file_handler, logging.StreamHandler()):
        h.setFormatter(fmt)
        log.addHandler(h)
    return log
