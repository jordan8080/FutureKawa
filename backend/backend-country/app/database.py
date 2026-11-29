"""Connexion PostgreSQL (SQLAlchemy)."""
import time

from sqlalchemy import create_engine, text
from sqlalchemy.orm import declarative_base, sessionmaker

from .config import DATABASE_URL

engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def wait_for_db(retries: int = 30, delay: float = 2.0):
    """Attend que Postgres soit prêt (utile au démarrage Docker)."""
    last_err = None
    for _ in range(retries):
        try:
            with engine.connect():
                return
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            time.sleep(delay)
    raise RuntimeError(f"Base de données indisponible: {last_err}")


def init_db(bind=None):
    from . import models  # noqa: F401  (enregistre les tables)
    bind = bind or engine
    Base.metadata.create_all(bind=bind)
    ensure_alert_dedup_index(bind)


def ensure_alert_dedup_index(bind) -> bool:
    """Ajoute l'index unique partiel d'anti-duplication sur une base EXISTANTE.

    `create_all` ne crée pas les index d'une table déjà présente : sans cette
    étape, les bases déployées avant l'anti-duplication n'en bénéficieraient pas.
    Si des doublons actifs existent déjà, l'index ne peut pas être créé : on le
    signale sans rien supprimer (le contrôle applicatif reste actif).
    """
    sql = text("CREATE UNIQUE INDEX IF NOT EXISTS uq_alerts_active_dedup_key "
               "ON alerts (dedup_key) WHERE status = 'active'")
    try:
        with bind.begin() as conn:
            conn.execute(sql)
        return True
    except Exception as exc:  # noqa: BLE001
        print(f"[DB] Index anti-doublon non créé (doublons actifs existants ?) : {exc}",
              flush=True)
        return False
