"""Base du central (comptes utilisateurs uniquement) — SQLAlchemy."""
import time

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL

_connect_args = {"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args=_connect_args)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_database(url: str = DATABASE_URL, retries: int = 30, delay: float = 2.0):
    """Crée la base PostgreSQL du central si elle n'existe pas encore.

    `init.sql` n'est exécuté qu'à la toute première initialisation du volume
    Postgres : sur un déploiement existant, la base `futurekawa_central` n'existe
    pas. On la crée ici (sans toucher aux bases pays). Attend aussi que Postgres
    soit joignable.
    """
    parsed = make_url(url)
    if not parsed.drivername.startswith("postgresql"):
        return
    admin_engine = create_engine(parsed.set(database="postgres"),
                                 isolation_level="AUTOCOMMIT", pool_pre_ping=True)
    last_err = None
    try:
        for _ in range(retries):
            try:
                with admin_engine.connect() as conn:
                    exists = conn.execute(
                        text("SELECT 1 FROM pg_database WHERE datname = :n"),
                        {"n": parsed.database},
                    ).scalar()
                    if not exists:
                        conn.execute(text(f'CREATE DATABASE "{parsed.database}"'))
                        print(f"[DB] Base {parsed.database} créée.", flush=True)
                return
            except Exception as exc:  # noqa: BLE001
                last_err = exc
                time.sleep(delay)
    finally:
        admin_engine.dispose()
    raise RuntimeError(f"Base de données indisponible: {last_err}")


def init_db(bind=None):
    from . import models  # noqa: F401  (enregistre les tables)
    Base.metadata.create_all(bind=bind or engine)
