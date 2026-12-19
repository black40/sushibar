import os

SECRET_KEY = os.environ["SECRET_KEY"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]
HTTPS_ONLY = os.environ.get("HTTPS_ONLY", "0") == "1"
TIMEZONE = os.environ.get("TIMEZONE", "Europe/Warsaw")
SITE_NAME = os.environ.get("SITE_NAME", "SushiBar")
SITE_URL = os.environ.get("SITE_URL", "").rstrip("/")
PHONE = os.environ.get("PHONE", "")
ADDRESS = os.environ.get("ADDRESS", "")
TELEGRAM_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT = os.environ.get("TELEGRAM_CHAT_ID", "")
