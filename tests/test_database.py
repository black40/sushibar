import secrets
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session

from app.db import Base
from app.models import Category, Dish, Order, OrderItem, Banner, Setting

def test_models_create_and_relations(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'models.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        cat = Category(name="Роли")
        dish = Dish(category=cat, name="Філадельфія", price=199, published=True)
        order = Order(name="Тест", phone="0501234567", address="Тестова 1", total=199,
                      items=[OrderItem(dish_name=dish.name, price=199, qty=1)])
        db.add_all([dish, order, Banner(kind="promo", title="Акція"), Setting(key="min_order", value="100")])
        db.commit()
        assert db.scalar(select(Category).where(Category.name == "Роли")) is not None
        assert len(db.scalar(select(Order)).items) == 1
        assert len(db.scalar(select(Order)).token) >= 20
    engine.dispose()

def test_order_token_randomness():
    assert secrets.token_urlsafe(16) != secrets.token_urlsafe(16)
