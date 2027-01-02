import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Тести завжди беруть свої значення, а не ті, що лежать у вашому .env (інакше пароль не збігся б,
# а замовлення в тестах відправляли б справжні повідомлення в Telegram).
os.environ.update(
    SECRET_KEY="test-secret-key-" + "x" * 48,
    ADMIN_PASSWORD="test-admin-password",
    HTTPS_ONLY="0",
    TELEGRAM_BOT_TOKEN="",
    TELEGRAM_CHAT_ID="",
    TIMEZONE="Europe/Kyiv",
    ADMIN_SESSION_HOURS="12",
    LOG_TO_FILE="0",
)

@pytest.fixture
def fake_request():
    class R:
        session = {}
    return R()
