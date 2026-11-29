"""Configuration commune des tests du central (fixtures + base isolée).

- Base SQLite EN MÉMOIRE (StaticPool) : on ne touche jamais au PostgreSQL réel.
- Les backends pays sont simulés (`fake_countries`) : aucun appel réseau.
- Le TestClient est créé SANS context manager : le lifespan (création de base,
  amorçage des comptes) n'est donc PAS déclenché.
"""
import os

# IMPORTANT : doit être défini avant tout import de app.*
os.environ["DATABASE_URL"] = "sqlite://"
os.environ["JWT_SECRET"] = "secret-de-test"
os.environ["INTERNAL_API_TOKEN"] = "jeton-interne-test"

import bcrypt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import country_client, models, security
from app.database import Base, get_db
from app.main import app

# Hachage rapide en test (le coût par défaut de bcrypt ralentirait la suite).
_real_gensalt = bcrypt.gensalt
security.bcrypt.gensalt = lambda *a, **k: _real_gensalt(rounds=4)

TEST_ENGINE = create_engine("sqlite://", connect_args={"check_same_thread": False},
                            poolclass=StaticPool)
TestingSessionLocal = sessionmaker(bind=TEST_ENGINE, autocommit=False, autoflush=False)

PASSWORD = "MotDePasse123"


@pytest.fixture()
def db_session():
    Base.metadata.create_all(bind=TEST_ENGINE)
    db = TestingSessionLocal()
    security.login_throttle.reset()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=TEST_ENGINE)


@pytest.fixture()
def client(db_session):
    def _override_get_db():
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()


class FakeCountries:
    """Remplace country_client.call : enregistre les appels, renvoie 200 + écho."""

    def __init__(self):
        self.calls = []
        self.responses = {}  # (method, path) -> (status, data)

    async def call(self, country, method, path, *, params=None, json=None):
        self.calls.append((country, method, path, json))
        if (method, path) in self.responses:
            return self.responses[(method, path)]
        if method == "GET":
            return 200, []
        return 200, {"ok": True, "country": country, "path": path}


@pytest.fixture()
def fake_countries(monkeypatch):
    fake = FakeCountries()
    monkeypatch.setattr(country_client, "call", fake.call)
    return fake


# ─── Helpers ─────────────────────────────────────────────────────────────────
def make_user(db, email="user@futurekawa.com", role="utilisateur", country=None,
              password=PASSWORD, is_active=True, full_name="Test User"):
    user = models.User(email=email, full_name=full_name, role=role, country=country,
                       is_active=is_active, password_hash=security.hash_password(password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def auth(user):
    token, _ = security.create_access_token(user)
    return {"Authorization": f"Bearer {token}"}
