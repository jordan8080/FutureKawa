"""Rôles, permissions et dépendances FastAPI d'authentification / autorisation.

Toutes les vérifications sont faites ICI, côté serveur : l'interface masque
seulement les actions non autorisées (elle lit la liste `permissions` renvoyée
par /api/auth/me), mais c'est le central qui accepte ou refuse chaque requête.

| Rôle         | Lecture                | Écriture (lots,      | Pays, users, |
|              |                        | entrepôts, alertes)  | simulation   |
|--------------|------------------------|----------------------|--------------|
| admin        | tous les pays          | tous les pays        | oui          |
| gestionnaire | uniquement SON pays    | uniquement SON pays  | non          |
| utilisateur  | son pays s'il en a un, | non (lecture seule)  | non          |
|              | sinon tous (siège)     |                      |              |
"""
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from . import models
from .database import get_db
from .security import decode_access_token

ADMIN, MANAGER, USER = "admin", "gestionnaire", "utilisateur"
ROLES = (ADMIN, MANAGER, USER)

ROLE_LABELS = {ADMIN: "Administrateur", MANAGER: "Gestionnaire", USER: "Utilisateur"}

PERMISSIONS = {
    "data:read": {ADMIN, MANAGER, USER},
    "lots:write": {ADMIN, MANAGER},
    "warehouses:write": {ADMIN, MANAGER},
    "alerts:resolve": {ADMIN, MANAGER},
    "simulation:manage": {ADMIN},
    "countries:manage": {ADMIN},
    "users:manage": {ADMIN},
}

# Permissions limitées au pays du gestionnaire (l'admin n'a pas de restriction).
COUNTRY_SCOPED = {"lots:write", "warehouses:write", "alerts:resolve"}


def permissions_for(role: str) -> list[str]:
    return sorted(p for p, roles in PERMISSIONS.items() if role in roles)


def has_permission(user: models.User, permission: str) -> bool:
    return user.role in PERMISSIONS.get(permission, set())


def can_act_on_country(user: models.User, permission: str, country: str | None) -> bool:
    if not has_permission(user, permission):
        return False
    if permission in COUNTRY_SCOPED and user.role == MANAGER:
        return country is not None and country == user.country
    return True


def visible_countries(user: models.User, all_countries) -> list[str]:
    """Pays dont l'utilisateur peut LIRE les données.

    L'admin voit tout. Un gestionnaire ne voit que son pays. Un utilisateur
    rattaché à un pays ne voit que celui-ci ; sans pays (siège), il voit tout.
    """
    countries = list(all_countries)
    if user.role == ADMIN:
        return countries
    if user.role == MANAGER:
        return [c for c in countries if c == user.country]
    if user.country:
        return [c for c in countries if c == user.country]
    return countries


def can_view_country(user: models.User, country: str | None, all_countries) -> bool:
    return country is not None and country in visible_countries(user, all_countries)


_bearer = HTTPBearer(auto_error=False)

_UNAUTHORIZED = {"WWW-Authenticate": "Bearer"}


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> models.User:
    """Utilisateur authentifié (jeton Bearer valide, compte actif). Sinon 401.

    Le rôle et le pays sont relus en base à chaque requête : un changement de
    rôle ou une désactivation s'applique immédiatement.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Authentification requise",
                            headers=_UNAUTHORIZED)
    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise HTTPException(status_code=401, detail="Session invalide ou expirée",
                            headers=_UNAUTHORIZED)
    try:
        user = db.get(models.User, int(payload["sub"]))
    except (TypeError, ValueError):
        user = None
    if user is None or not user.is_active or user.token_version != payload.get("tv"):
        raise HTTPException(status_code=401, detail="Session invalide ou expirée",
                            headers=_UNAUTHORIZED)
    return user


def require(permission: str):
    """Dépendance : exige une permission (403 sinon)."""
    def _dependency(user: models.User = Depends(get_current_user)) -> models.User:
        if not has_permission(user, permission):
            raise HTTPException(status_code=403,
                                detail="Action non autorisée pour votre rôle")
        return user
    return _dependency


def ensure_country_scope(user: models.User, permission: str, country: str | None):
    """Vérifie qu'un utilisateur peut agir sur ce pays (403 sinon)."""
    if not can_act_on_country(user, permission, country):
        raise HTTPException(
            status_code=403,
            detail="Action limitée au pays dont vous êtes gestionnaire",
        )
