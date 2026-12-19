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
