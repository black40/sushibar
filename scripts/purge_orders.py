"""Знеособлює персональні дані в замовленнях, старших за строк зберігання.

Запуск з кореня проєкту:
    make purge                    (строк із RETENTION_YEARS, за замовчуванням 3 роки)
    make purge ARGS=--dry-run     (лише показати, скільки замовлень буде оброблено)

Склад і суми лишаються для обліку; ім'я, телефон, адреса й коментар стираються,
а публічне посилання на замовлення перестає працювати."""
import argparse
import os
import secrets
from datetime import timedelta

from sqlalchemy import select

from app.db import SessionLocal
from app.models import Order
from app.timeutil import local_now


def purge(db, years: int, dry_run: bool = False) -> int:
    cutoff = local_now() - timedelta(days=365 * years)
    orders = db.scalars(select(Order).where(Order.created_at < cutoff, Order.phone != "")).all()
    if not dry_run:
        for order in orders:
            order.name, order.phone, order.address, order.comment = "Видалено", "", "", ""
            order.token = secrets.token_urlsafe(16)
        db.commit()
    return len(orders)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--years", type=int, default=int(os.environ.get("RETENTION_YEARS", "3")))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.years < 1:
        parser.error("--years має бути не менше 1")
    with SessionLocal() as db:
        count = purge(db, args.years, args.dry_run)
    print(("Було б знеособлено" if args.dry_run else "Знеособлено") + f" замовлень: {count} (старші за {args.years} р.)")


if __name__ == "__main__":
    main()
