"""Tables SQLAlchemy du central : comptes utilisateurs."""
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, DateTime, Integer, String

from .database import Base


def utcnow():
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, autoincrement=True)
    email = Column(String, nullable=False, unique=True, index=True)  # normalisé (minuscules)
    full_name = Column(String, nullable=False)
    role = Column(String, nullable=False, default="utilisateur")  # admin|gestionnaire|utilisateur
    country = Column(String, nullable=True)  # pays géré (obligatoire pour un gestionnaire)
    is_active = Column(Boolean, nullable=False, default=True)
    password_hash = Column(String, nullable=False)
    # Incrémenté à chaque changement de mot de passe / désactivation : invalide
    # immédiatement les jetons déjà émis.
    token_version = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow,
                        onupdate=utcnow)
    last_login_at = Column(DateTime(timezone=True), nullable=True)
