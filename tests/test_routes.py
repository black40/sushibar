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

@pytest.fixture(autouse=True)
def clean_state(webapp):
    """Кожен тест починає як новий відвідувач: без cookie, із порожніми лімітерами й свіжими налаштуваннями."""
    from app import routes_admin, routes_public, settings
    webapp[0].cookies.clear()
    for limiter in (routes_public.checkout_limiter, routes_public.find_limiter, routes_admin.login_limiter):
        limiter.hits.clear()
    settings.invalidate()
    yield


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


# ---------- повний шлях замовлення ----------
ORDER_FORM = {"name": "Іван", "phone": "+380501234567", "payment": "cash", "comment": "",
              "accept_terms": "on", "accept_privacy": "on"}


def seed_dish(db, name="Тестовий рол", price=100.0, published=True):
    from app.models import Category, Dish
    with db.SessionLocal() as s:
        cat = s.scalar(select(Category).where(Category.name == "Тест")) or Category(name="Тест")
        dish = Dish(category=cat, name=name, price=price, published=published)
        s.add(dish)
        s.commit()
        return dish.id


def last_order(db):
    from app.models import Order
    with db.SessionLocal() as s:
        return s.scalars(select(Order).order_by(Order.id.desc())).first()


def count_orders(db):
    from app.models import Order
    with db.SessionLocal() as s:
        return len(s.scalars(select(Order)).all())


def add_to_cart(client, dish_id):
    token = csrf(client, "/")
    assert client.post(f"/cart/{dish_id}/add", data={"csrf": token, "next": "/"}).status_code == 303


def place_order(client, drop=(), **overrides):
    token = csrf(client, "/find-order")  # ця сторінка завжди містить CSRF-токен, навіть при порожньому кошику
    data = {**ORDER_FORM, "csrf": token, **overrides}
    for key in drop:
        data.pop(key, None)
    return client.post("/checkout", data=data)


def test_pickup_order_flow(webapp):
    client, db = webapp
    dish_id = seed_dish(db, price=100.0)
    add_to_cart(client, dish_id)
    page = client.get("/checkout?mode=pickup")
    assert page.status_code == 200 and 'name="address"' not in page.text
    resp = place_order(client, fulfillment="pickup", address="має ігноруватися")
    assert resp.status_code == 303 and resp.headers["location"].startswith("/order/")
    assert client.get(resp.headers["location"]).status_code == 200
    order = last_order(db)
    assert (order.fulfillment, order.address, order.delivery, order.total) == ("pickup", "", 0, 100.0)
    assert "Кошик порожній" in client.get("/cart").text


def test_delivery_requires_address(webapp):
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    before = count_orders(db)
    assert place_order(client, fulfillment="delivery", address="").status_code == 422
    assert count_orders(db) == before


@pytest.mark.parametrize("missing", ["accept_terms", "accept_privacy"])
def test_consent_is_required(webapp, missing):
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    before = count_orders(db)
    assert place_order(client, drop=(missing,), fulfillment="pickup").status_code == 422
    assert count_orders(db) == before


def test_unavailable_payment_is_rejected(webapp):
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    before = count_orders(db)
    assert place_order(client, fulfillment="pickup", payment="online").status_code == 422
    assert count_orders(db) == before


def test_unpublished_dish_cannot_be_added(webapp):
    client, db = webapp
    hidden = seed_dish(db, name="Прихована", published=False)
    add_to_cart(client, seed_dish(db, name="Видима"))  # щоб на сторінці були форми з CSRF
    token = csrf(client, "/")
    client.post(f"/cart/{hidden}/add", data={"csrf": token, "next": "/"})
    assert "Прихована" not in client.get("/cart").text


def test_closed_restaurant_blocks_checkout(webapp):
    import json
    from app import settings
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    before = count_orders(db)
    with db.SessionLocal() as s:
        settings.save(s, {"hours": json.dumps({str(d): None for d in range(7)})})
    try:
        resp = place_order(client, fulfillment="pickup")
        assert resp.status_code == 422 and "зачинені" in resp.text
        assert count_orders(db) == before
    finally:
        with db.SessionLocal() as s:
            settings.save(s, {"hours": "{}"})


def test_order_lookup_by_number_and_phone(webapp):
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    assert place_order(client, fulfillment="pickup").status_code == 303
    order = last_order(db)
    client.cookies.clear()  # «інший пристрій»: списку замовлень уже немає
    token = csrf(client, "/find-order")
    wrong = client.post("/find-order", data={"csrf": token, "number": str(order.id), "phone": "0509999999"})
    assert wrong.status_code == 422
    right = client.post("/find-order", data={"csrf": token, "number": str(order.id), "phone": "050 123 45 67"})
    assert right.status_code == 303 and right.headers["location"] == f"/order/{order.token}"
    assert f"№{order.id}" in client.get("/orders").text


def test_duplicate_submit_creates_one_order(webapp):
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    before = count_orders(db)
    first = place_order(client, fulfillment="pickup", order_key="dup-key-1")
    second = place_order(client, fulfillment="pickup", order_key="dup-key-1")  # повторна відправка тієї самої форми
    assert first.status_code == 303 and second.status_code == 303
    assert first.headers["location"] == second.headers["location"]
    assert count_orders(db) == before + 1


def test_short_phone_is_rejected(webapp):
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    before = count_orders(db)
    assert place_order(client, fulfillment="pickup", phone="123456").status_code == 422
    assert count_orders(db) == before


def test_private_pages_are_not_cached(client):
    for path in ("/find-order", "/cart", "/admin/login"):
        assert client.get(path).headers.get("cache-control") == "no-store", path
    assert "no-store" not in client.get("/").headers.get("cache-control", "")


def test_admin_login_keeps_cart_and_csrf_token(webapp):
    client, db = webapp
    add_to_cart(client, seed_dish(db))
    token_before = csrf(client, "/cart")
    assert csrf(client, "/admin/login") == token_before
    resp = client.post("/admin/login", data={"csrf": token_before, "password": "test-admin-password"})
    assert resp.status_code == 303
    assert csrf(client, "/cart") == token_before  # сторінки, відкриті до входу, лишаються робочими
    assert "Страви:" in client.get("/cart").text  # кошик не загубився
