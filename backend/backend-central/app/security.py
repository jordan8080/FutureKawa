"""Hachage des mots de passe (bcrypt) et jetons d'accès (JWT HS256)."""
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt

from . import config

_SECRET = config.JWT_SECRET or secrets.token_urlsafe(48)
if not config.JWT_SECRET:
    print("[AUTH] JWT_SECRET non défini : secret aléatoire généré "
          "(les sessions seront perdues au redémarrage).", flush=True)

# bcrypt ignore au-delà de 72 octets : on refuse plutôt que de tronquer en silence.
MAX_PASSWORD_BYTES = 72
MIN_PASSWORD_LENGTH = 8


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return bcrypt.checkpw(password.encode("utf-8")[:MAX_PASSWORD_BYTES],
                              password_hash.encode("ascii"))
    except ValueError:
        return False


# Hash factice : vérifié quand l'email est inconnu, pour que le temps de réponse
# ne révèle pas l'existence d'un compte.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_dummy(password: str) -> None:
    verify_password(password, _DUMMY_HASH)


def password_problem(password: str) -> str | None:
    """Renvoie un message d'erreur si le mot de passe est trop faible."""
    if len(password) < MIN_PASSWORD_LENGTH:
        return f"Le mot de passe doit contenir au moins {MIN_PASSWORD_LENGTH} caractères."
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        return f"Le mot de passe ne doit pas dépasser {MAX_PASSWORD_BYTES} octets."
    if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
        return "Le mot de passe doit contenir au moins une lettre et un chiffre."
    return None


def create_access_token(user) -> tuple[str, int]:
    """Renvoie (jeton, durée de validité en secondes)."""
    now = datetime.now(timezone.utc)
    expires = timedelta(minutes=config.JWT_EXPIRE_MINUTES)
    payload = {
        "sub": str(user.id),
        "tv": user.token_version,
        "iat": now,
        "exp": now + expires,
    }
    return jwt.encode(payload, _SECRET, algorithm=config.JWT_ALGORITHM), int(
        expires.total_seconds())


def decode_access_token(token: str) -> dict | None:
    try:
        return jwt.decode(token, _SECRET, algorithms=[config.JWT_ALGORITHM],
                          options={"require": ["sub", "exp", "tv"]})
    except jwt.PyJWTError:
        return None


# ─── Anti force brute (mémoire du processus) ─────────────────────────────────
class LoginThrottle:
    """Verrouille un email après trop d'échecs de connexion consécutifs."""

    def __init__(self):
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        window = config.LOGIN_LOCK_MINUTES * 60
        return [t for t in self._failures.get(key, []) if now - t < window]

    def is_locked(self, key: str) -> bool:
        with self._lock:
            return len(self._recent(key, time.monotonic())) >= config.LOGIN_MAX_FAILURES

    def failure(self, key: str) -> None:
        with self._lock:
            now = time.monotonic()
            self._failures[key] = self._recent(key, now) + [now]

    def success(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def reset(self) -> None:
        with self._lock:
            self._failures.clear()


login_throttle = LoginThrottle()
