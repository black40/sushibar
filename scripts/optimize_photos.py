"""Одноразово стискає фото, завантажені до появи автоматичного стиснення.

Запуск із кореня проєкту: make optimize  (перед цим зробіть make backup)
"""
from sqlalchemy import select

from app.db import SessionLocal
from app.images import process_photo
from app.models import Dish


def main():
    done = saved = 0
    with SessionLocal() as db:
        for d in db.scalars(select(Dish).where(Dish.has_photo)):
            old = len(d.photo or b"")
            if not old or (d.photo_type == "image/webp" and old < 200_000):
                continue
            try:
                data, ctype = process_photo(d.photo)
            except ValueError:
                print(f"Пропущено: страва #{d.id} «{d.name}» (не вдалося прочитати фото)")
                continue
            if len(data) < old:
                d.photo, d.photo_type = data, ctype
                done += 1
                saved += old - len(data)
        db.commit()
    print(f"Оптимізовано фото: {done}, зекономлено {saved / 1_000_000:.1f} МБ")


if __name__ == "__main__":
    main()
