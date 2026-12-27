import pytest
from app.settings import _num, delivery_cost, order_blocker

@pytest.mark.parametrize("value,expected", [("12,5", 12.5), ("-4", 0), ("bad", 0), (None, 0), ("inf", 0), ("-inf", 0), ("nan", 0)])
def test_num(value, expected):
    assert _num(value) == expected

def test_delivery_rules():
    cfg = {"delivery_fee": 50.0, "free_from": 500.0}
    assert delivery_cost(cfg, 200) == 50
    assert delivery_cost(cfg, 500) == 0
    assert delivery_cost({**cfg, "delivery_fee": 0}, 10) == 0

def test_minimum_order():
    cfg = {"hours": {}, "min_order": 300.0}
    assert "300" in order_blocker(cfg, 200)
    assert order_blocker(cfg, 300) is None
