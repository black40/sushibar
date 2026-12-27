import pytest

from app.routes_admin import parse_dish

BASE = {"category": "Роли", "name": "Філа", "price": "100"}


@pytest.mark.parametrize("price,ok,expected", [
    ("100", True, 100.0), ("12,5", True, 12.5), ("0", True, 0.0), ("", True, 0.0),
    ("-1", False, 0), ("abc", False, 0), ("inf", False, 0), ("-inf", False, 0), ("nan", False, 0),
])
def test_dish_price(price, ok, expected):
    values, errors = parse_dish({**BASE, "price": price})
    assert (not errors) is ok
    assert values["price"] == expected


def test_dish_required_and_limits():
    assert parse_dish({**BASE, "name": ""})[1]
    assert parse_dish({**BASE, "category": ""})[1]
    assert parse_dish({**BASE, "name": "я" * 121})[1]
    assert parse_dish({**BASE, "allergens": "я" * 201})[1]
    assert not parse_dish({**BASE, "name": "я" * 120})[1]


def test_dish_published_checkbox():
    assert parse_dish({**BASE, "published": "on"})[0]["published"] is True
    assert parse_dish(BASE)[0]["published"] is False
