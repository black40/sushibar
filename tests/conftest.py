import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

os.environ.setdefault("SECRET_KEY", "test-secret-key-" + "x" * 48)
os.environ.setdefault("ADMIN_PASSWORD", "test-admin-password")
os.environ.setdefault("HTTPS_ONLY", "0")

@pytest.fixture
def fake_request():
    class R:
        session = {}
    return R()
