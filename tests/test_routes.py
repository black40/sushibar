"""HTTP smoke + інтеграція з тимчасовою SQLite-БД."""
import importlib
import sys

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

@pytest.fixture(scope="module")
def webapp(tmp_path_factory):
    # Важливо: app.main імпортуємо лише після заміни engine і SessionLocal.
    import app.db as db
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    path = tmp_path_factory.mktemp("sushibar-http") / "test.db"
    engine = create_engine(f"sqlite:///{path}", connect_args={"check_same_thread": False})
    old_engine, old_factory = db.engine, db.SessionLocal
    db.engine = engine
    db.SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
    import app.models  # noqa: F401
    db.Base.metadata.create_all(engine)
    # modules importing SessionLocal directly need rebinding
    import app.settings as settings
    import app.menu as menu
    old_settings, old_menu = settings.SessionLocal, menu.SessionLocal
    settings.SessionLocal = db.SessionLocal
    menu.SessionLocal = db.SessionLocal
    settings.invalidate()
    menu._cache["t"] = 0.0
    sys.modules.pop("app.main", None)
    try:
        main = importlib.import_module("app.main")
        with TestClient(main.app, follow_redirects=False) as client:
            yield client, db
    finally:
        settings.SessionLocal, menu.SessionLocal = old_settings, old_menu
        db.engine, db.SessionLocal = old_engine, old_factory
        engine.dispose()

@pytest.fixture
def client(webapp):
    return webapp[0]

def csrf(client, path="/"):
    import re
    html = client.get(path).text
    match = re.search(r'<input[^>]*name="csrf"[^>]*value="([^"]+)"', html)
    assert match is not None, f"No CSRF input at {path}"
    return match.group(1)

def test_public_pages(client):
    for path in ("/", "/cart", "/find-order", "/about", "/privacy", "/delivery", "/allergens", "/robots.txt"):
        assert client.get(path).status_code == 200, path

def test_admin_requires_login(client):
    resp = client.get("/admin")
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login"

def test_csrf_rejects_missing(client):
    assert client.post("/cart/clear", data={}).status_code == 403

def test_login_wrong_then_correct(client):
    token = csrf(client, "/admin/login")
    assert client.post("/admin/login", data={"csrf": token, "password": "wrong"}).status_code == 401
    resp = client.post("/admin/login", data={"csrf": token, "password": "test-admin-password"})
    assert resp.status_code == 303
    assert client.get("/admin").status_code == 200
    token = csrf(client, "/admin/dish/new")
    resp = client.post("/admin/logout", data={"csrf": token})
    assert resp.status_code == 303
    assert client.get("/admin").status_code == 303

def test_checkout_empty_cart(client):
    assert client.get("/checkout").status_code == 303

def test_order_lookup_bad_data(client):
    token = csrf(client, "/find-order")
    resp = client.post("/find-order", data={"csrf": token, "number": "123", "phone": "+380501234567"})
    assert resp.status_code == 422

def test_robots(client):
    text = client.get("/robots.txt").text
    assert "Disallow: /admin" in text
