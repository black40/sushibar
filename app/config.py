import os
import warnings

SECRET_KEY = os.environ["SECRET_KEY"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]
HTTPS_ONLY = os.environ.get("HTTPS_ONLY", "0") == "1"
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Kyiv")
SITE_NAME = os.environ.get("SITE_NAME", "SushiBar")
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
PHONE = os.environ.get("PHONE", "")
ADDRESS = os.environ.get("ADDRESS", "")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
ADMIN_SESSION_HOURS = int(os.environ.get("ADMIN_SESSION_HOURS", "12"))

_WEAK = {"change-me", "changeme", "secret", "password", "admin", "12345678", "test"}


def check_secrets(secret_key: str, admin_password: str) -> list[str]:
    problems = []
    if len(secret_key) < 32 or secret_key.lower() in _WEAK:
        problems.append("SECRET_KEY має бути випадковим рядком від 32 символів (згенеруйте командою make secret)")
    if len(admin_password) < 10 or admin_password.lower() in _WEAK:
        problems.append("ADMIN_PASSWORD має бути не коротшим за 10 символів і не типовим")
    return problems


_problems = check_secrets(SECRET_KEY, ADMIN_PASSWORD)
if _problems:
    if HTTPS_ONLY:  # на бойовому сервері слабкі секрети заборонені
        raise RuntimeError("; ".join(_problems))
    warnings.warn("Слабкі налаштування безпеки (для розробки допустимо): " + "; ".join(_problems))
