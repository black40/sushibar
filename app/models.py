import secrets
from datetime import datetime

from sqlalchemy import ForeignKey, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base
from .timeutil import local_now


class Category(Base):
    __tablename__ = "categories"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    position: Mapped[int] = mapped_column(default=0)
    dishes: Mapped[list["Dish"]] = relationship(
        back_populates="category", cascade="all, delete-orphan", passive_deletes=True
    )


class Dish(Base):
    __tablename__ = "dishes"
    id: Mapped[int] = mapped_column(primary_key=True)
    category_id: Mapped[int] = mapped_column(ForeignKey("categories.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    description: Mapped[str] = mapped_column(Text, default="")
    ingredients: Mapped[str] = mapped_column(Text, default="")
    allergens: Mapped[str] = mapped_column(String(200), default="")
    price: Mapped[float] = mapped_column(default=0)
    published: Mapped[bool] = mapped_column(default=True)
    position: Mapped[int] = mapped_column(default=0)
    has_photo: Mapped[bool] = mapped_column(default=False)
    photo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    photo_type: Mapped[str | None] = mapped_column(String(40))
    category: Mapped[Category] = relationship(back_populates="dishes")


class Order(Base):
    __tablename__ = "orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(default=local_now)
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(40))
    address: Mapped[str] = mapped_column(Text)
    comment: Mapped[str] = mapped_column(Text, default="")
    total: Mapped[float] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="new")
    delivery: Mapped[float] = mapped_column(default=0)
    payment: Mapped[str] = mapped_column(String(20), default="cash")
    fulfillment: Mapped[str] = mapped_column(String(10), default="delivery")  # delivery | pickup
    token: Mapped[str] = mapped_column(String(32), unique=True, index=True,
                                       default=lambda: secrets.token_urlsafe(16))
    idempotency_key: Mapped[str | None] = mapped_column(String(40), unique=True, index=True)  # проти дублів при повторному POST
    items: Mapped[list["OrderItem"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)


class OrderItem(Base):
    __tablename__ = "order_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    order_id: Mapped[int] = mapped_column(ForeignKey("orders.id", ondelete="CASCADE"))
    dish_name: Mapped[str] = mapped_column(String(120))
    price: Mapped[float]
    qty: Mapped[int]


class Setting(Base):
    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class Banner(Base):
    """Головний банер, акція або блок «Про нас»: керується лише з адмін-панелі."""
    __tablename__ = "banners"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(10))
    title: Mapped[str] = mapped_column(String(120))
    text: Mapped[str] = mapped_column(Text, default="")
    button_text: Mapped[str] = mapped_column(String(40), default="")
    link: Mapped[str] = mapped_column(String(300), default="")
    position: Mapped[int] = mapped_column(default=0)
    published: Mapped[bool] = mapped_column(default=True)
    has_image: Mapped[bool] = mapped_column(default=False)
    version: Mapped[int] = mapped_column(default=1)  # змінюється разом із фото, щоб браузер не тримав старе
    image: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    image_type: Mapped[str | None] = mapped_column(String(40))
