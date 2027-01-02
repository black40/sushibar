import secrets
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

BASE = Path(__file__).resolve().parent.parent
engine = create_engine(f"sqlite:///{BASE / 'sushi.db'}")


@event.listens_for(engine, "connect")
def _pragmas(conn, _):
    cur = conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    with SessionLocal() as session:
        yield session


def migrate():
    """Створює таблиці й додає колонки, яких бракує в старій базі (до появи Alembic)."""
    Base.metadata.create_all(engine)
    with engine.begin() as conn:
        cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(orders)")}
        if "status" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN status VARCHAR(20) NOT NULL DEFAULT 'new'")
        if "payment" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN payment VARCHAR(20) NOT NULL DEFAULT 'cash'")
        if "idempotency_key" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN idempotency_key VARCHAR(40)")
            conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_orders_idempotency_key ON orders(idempotency_key)")
        if "fulfillment" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN fulfillment VARCHAR(10) NOT NULL DEFAULT 'delivery'")
        if "delivery" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN delivery FLOAT NOT NULL DEFAULT 0")
        if "token" not in cols:
            conn.exec_driver_sql("ALTER TABLE orders ADD COLUMN token VARCHAR(32)")
            for (oid,) in conn.exec_driver_sql("SELECT id FROM orders").fetchall():
                conn.exec_driver_sql("UPDATE orders SET token=? WHERE id=?", (secrets.token_urlsafe(16), oid))
            conn.exec_driver_sql("CREATE UNIQUE INDEX IF NOT EXISTS ix_orders_token ON orders(token)")
        dish_cols = {r[1] for r in conn.exec_driver_sql("PRAGMA table_info(dishes)")}
        if "allergens" not in dish_cols:
            conn.exec_driver_sql("ALTER TABLE dishes ADD COLUMN allergens VARCHAR(200) NOT NULL DEFAULT ''")
        for table in ("categories", "dishes"):
            table_cols = {r[1] for r in conn.exec_driver_sql(f"PRAGMA table_info({table})")}
            if "position" not in table_cols:
                conn.exec_driver_sql(f"ALTER TABLE {table} ADD COLUMN position INTEGER NOT NULL DEFAULT 0")
