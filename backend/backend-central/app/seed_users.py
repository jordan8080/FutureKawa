"""Amorçage idempotent des comptes (uniquement si la base utilisateurs est vide).

- Un administrateur (ADMIN_EMAIL / ADMIN_PASSWORD). Sans ADMIN_PASSWORD, un mot de
  passe aléatoire est généré et affiché UNE fois dans les logs du central.
- Optionnel (SEED_DEMO_USERS=true) : un gestionnaire par pays (les responsables
  pays du référentiel) et un utilisateur en lecture seule.
"""
import secrets

from sqlalchemy.orm import Session

from . import config, models
from .permissions import ADMIN, MANAGER, USER
from .security import hash_password, password_problem

DEMO_USERS = [
    ("c.oliveira@futurekawa.com", "Carlos Oliveira", MANAGER, "brazil"),
    ("m.garcia@futurekawa.com", "María García", MANAGER, "ecuador"),
    ("a.martinez@futurekawa.com", "Andrés Martínez", MANAGER, "colombia"),
    ("lecteur@futurekawa.com", "Lecteur Siège", USER, None),
]


def _password_or_generate(value: str, label: str) -> str:
    if value:
        problem = password_problem(value)
        if problem:
            raise RuntimeError(f"{label} invalide : {problem}")
        return value
    generated = secrets.token_urlsafe(12) + "1a"
    print(f"[USERS] {label} non défini — mot de passe généré : {generated}", flush=True)
    return generated


def run_user_seed(db: Session):
    if db.query(models.User).count() > 0:
        return

    admin_pwd = _password_or_generate(config.ADMIN_PASSWORD, "ADMIN_PASSWORD")
    db.add(models.User(email=config.ADMIN_EMAIL.strip().lower(), full_name=config.ADMIN_NAME,
                       role=ADMIN, country=None, password_hash=hash_password(admin_pwd)))
    created = [config.ADMIN_EMAIL]

    if config.SEED_DEMO_USERS:
        demo_pwd = _password_or_generate(config.DEMO_PASSWORD, "DEMO_PASSWORD")
        demo_hash = hash_password(demo_pwd)
        for email, name, role, country in DEMO_USERS:
            db.add(models.User(email=email, full_name=name, role=role, country=country,
                               password_hash=demo_hash))
            created.append(email)

    db.commit()
    print(f"[USERS] Comptes créés : {', '.join(created)}", flush=True)
