from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.cart import get_cart, save_cart
from app.hours import is_open, next_open, parse_form, lines
from app.ordering import move
from app.phones import norm_phone
from app.payments import is_available, label, short
from app.banners import parse_form as banner_form
from app.security import safe_next, RateLimiter

@pytest.mark.parametrize("raw,expected", [
    ("+38 (050) 123-45-67", "380501234567"),
    ("0501234567", "380501234567"),
    ("80501234567", "380501234567"),
    ("00380501234567", "380501234567"),
    ("", ""),
])
def test_phone_normalization(raw, expected):
    assert norm_phone(raw) == expected

@pytest.mark.parametrize("url,expected", [
    ("/cart", "/cart"), ("/", "/"), ("//evil.example", "/safe"),
    ("https://evil.example", "/safe"), (r"/\evil", "/safe"),
])
def test_safe_redirect(url, expected):
    assert safe_next(url, "/safe") == expected

def test_cart_normalization(fake_request):
    fake_request.session = {"cart": {"1": 2, "2": 0, "3": 100, "abc": 4, "-4": 1}}
    assert get_cart(fake_request) == {1: 2}  # від'ємні id, нульова й завелика кількість, сміття відкидаються
    save_cart(fake_request, {1: 3})
    assert fake_request.session["cart"] == {"1": 3}

def test_payments():
    assert is_available("cash") and is_available("card")
    assert not is_available("online") and not is_available("unknown")
    assert label("cash") and short("cash")
    assert label("unknown") == "unknown"

class Item:
    def __init__(self, id, position):
        self.id, self.position = id, position

def test_move_up_down_and_missing():
    items = [Item(1, 4), Item(2, 8), Item(3, 9)]
    assert move(items, 2, "up")
    assert [x.id for x in items] == [2, 1, 3]
    assert [x.position for x in items] == [0, 1, 2]
    assert move(items, 2, "down")
    assert [x.id for x in items] == [1, 2, 3]
    assert not move(items, 999, "up")

@pytest.mark.parametrize("form,valid", [
    ({}, True),
    ({"closed_0": "on", **{f"closed_{i}": "on" for i in range(1, 7)}}, True),
    ({"open_0": "25:00", "close_0": "18:00"}, False),
])
def test_hours_parse(form, valid):
    hours, errors = parse_form(form)
    assert (not errors) is valid

def dt(day, hour, minute=0):
    return datetime(2026, 12, day, hour, minute, tzinfo=ZoneInfo("Europe/Kyiv"))

def test_hours_day_night_and_weekend():
    hours = {"0": ["18:00", "02:00"], "1": None, "2": ["11:00", "20:00"]}
    assert is_open(hours, dt(28, 19))
    assert is_open(hours, dt(29, 1))
    assert not is_open(hours, dt(29, 3))
    assert not is_open(hours, dt(30, 10))
    assert is_open(hours, dt(30, 11))
    assert "11:00" in next_open(hours, dt(29, 3))
    assert lines(hours)
    assert is_open({}, dt(29, 3))

def test_banner_validation():
    good = {"kind": "promo", "title": "Акція", "link": "/#menu", "position": "2"}
    v, errors = banner_form(good)
    assert not errors and v["position"] == 2
    for link in ("javascript:alert(1)", "//evil.example", "data:text/html,x"):
        _, errors = banner_form({**good, "link": link})
        assert errors
    _, errors = banner_form({**good, "position": "1000"})
    assert errors

def test_rate_limiter(monkeypatch):
    from fastapi import HTTPException
    lim = RateLimiter(2, 10, "test")
    clock = [100.0]
    monkeypatch.setattr("app.security.time.monotonic", lambda: clock[0])
    lim.check("ip")
    lim.check("ip")
    with pytest.raises(HTTPException) as exc:
        lim.check("ip")
    assert exc.value.status_code == 429
    clock[0] = 111.0
    lim.check("ip")
