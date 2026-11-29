"""Routes d'authentification (/api/auth) et de gestion des utilisateurs (/api/users).

Routes synchrones (`def`) : FastAPI les exécute dans un pool de threads, les accès
base ne bloquent donc pas la boucle asynchrone du central.
"""
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from . import models, schemas
from .config import COUNTRIES
from .database import get_db
from .permissions import (ADMIN, MANAGER, ROLE_LABELS, ROLES, get_current_user,
                          permissions_for, require)
from .security import (create_access_token, hash_password, login_throttle,
                       password_problem, verify_dummy, verify_password)

auth_router = APIRouter(prefix="/api/auth", tags=["auth"])
users_router = APIRouter(prefix="/api/users", tags=["users"])

_LAST_ADMIN = "Impossible : il doit rester au moins un administrateur actif."


# ─── Helpers ─────────────────────────────────────────────────────────────────
def to_me(user: models.User) -> schemas.MeOut:
    return schemas.MeOut(**schemas.UserOut.model_validate(user).model_dump(),
                         permissions=permissions_for(user.role))


def _token_response(user: models.User) -> schemas.TokenOut:
    token, expires_in = create_access_token(user)
    return schemas.TokenOut(access_token=token, expires_in=expires_in, user=to_me(user))


def _clean_name(name: str) -> str:
    name = (name or "").strip()
    if not name:
        raise HTTPException(status_code=422, detail="Le nom complet est obligatoire")
    return name


def _check_password(password: str):
    problem = password_problem(password or "")
    if problem:
        raise HTTPException(status_code=422, detail=problem)


def _resolve_role_country(role: str, country: str | None) -> str | None:
    """Valide le couple rôle / pays ; renvoie le pays à enregistrer."""
    if role not in ROLES:
        raise HTTPException(status_code=422,
                            detail=f"Rôle invalide : {role}. Valeurs : {list(ROLES)}")
    if role == MANAGER:
        if not country:
            raise HTTPException(status_code=422,
                                detail="Un gestionnaire doit être rattaché à un pays")
        if country not in COUNTRIES:
            raise HTTPException(status_code=422, detail=f"Pays inconnu : {country}")
        return country
    return None  # admin : global ; utilisateur : lecture seule sur tous les pays


def _email_taken(db: Session, email: str, exclude_id: int | None = None) -> bool:
    q = db.query(models.User).filter(models.User.email == email)
    if exclude_id is not None:
        q = q.filter(models.User.id != exclude_id)
    return db.query(q.exists()).scalar()


def _active_admin_count(db: Session) -> int:
    return (db.query(models.User)
            .filter(models.User.role == ADMIN, models.User.is_active.is_(True))
            .count())


def _get_user_or_404(db: Session, user_id: int) -> models.User:
    user = db.get(models.User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Utilisateur introuvable")
    return user


# ─── Authentification / profil ───────────────────────────────────────────────
@auth_router.post("/login", response_model=schemas.TokenOut)
def login(payload: schemas.LoginIn, db: Session = Depends(get_db)):
    if login_throttle.is_locked(payload.email):
        raise HTTPException(status_code=429,
                            detail="Trop de tentatives échouées. Réessayez plus tard.")
    user = db.query(models.User).filter(models.User.email == payload.email).first()
    if user is None:
        verify_dummy(payload.password)  # temps de réponse constant
        ok = False
    else:
        ok = verify_password(payload.password, user.password_hash)
    if not ok or not user.is_active:
        login_throttle.failure(payload.email)
        # Message volontairement identique : ne révèle pas si le compte existe.
        raise HTTPException(status_code=401, detail="Email ou mot de passe incorrect")

    login_throttle.success(payload.email)
    user.last_login_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(user)
    return _token_response(user)


@auth_router.get("/me", response_model=schemas.MeOut)
def me(user: models.User = Depends(get_current_user)):
    return to_me(user)


@auth_router.patch("/me", response_model=schemas.MeOut)
def update_me(payload: schemas.ProfileUpdate, user: models.User = Depends(get_current_user),
              db: Session = Depends(get_db)):
    user.full_name = _clean_name(payload.full_name)
    db.commit()
    db.refresh(user)
    return to_me(user)


@auth_router.post("/me/password", response_model=schemas.TokenOut)
def change_my_password(payload: schemas.PasswordChange,
                       user: models.User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    if not verify_password(payload.current_password, user.password_hash):
        raise HTTPException(status_code=400, detail="Mot de passe actuel incorrect")
    _check_password(payload.new_password)
    user.password_hash = hash_password(payload.new_password)
    user.token_version += 1  # déconnecte les autres sessions
    db.commit()
    db.refresh(user)
    return _token_response(user)  # nouvelle session pour l'appareil courant


@auth_router.get("/roles", response_model=List[schemas.RoleOut])
def list_roles(_: models.User = Depends(get_current_user)):
    return [schemas.RoleOut(id=r, label=ROLE_LABELS[r], permissions=permissions_for(r))
            for r in ROLES]


# ─── Administration des utilisateurs (admin uniquement) ──────────────────────
@users_router.get("", response_model=List[schemas.UserOut])
def list_users(_: models.User = Depends(require("users:manage")),
               db: Session = Depends(get_db)):
    return db.query(models.User).order_by(models.User.id).all()


@users_router.post("", response_model=schemas.UserOut, status_code=201)
def create_user(payload: schemas.UserCreate,
                _: models.User = Depends(require("users:manage")),
                db: Session = Depends(get_db)):
    country = _resolve_role_country(payload.role, payload.country)
    _check_password(payload.password)
    if _email_taken(db, payload.email):
        raise HTTPException(status_code=409, detail="Un compte existe déjà avec cet email")
    user = models.User(
        email=payload.email, full_name=_clean_name(payload.full_name),
        role=payload.role, country=country, is_active=True,
        password_hash=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


@users_router.get("/{user_id}", response_model=schemas.UserOut)
def get_user(user_id: int, _: models.User = Depends(require("users:manage")),
             db: Session = Depends(get_db)):
    return _get_user_or_404(db, user_id)


@users_router.patch("/{user_id}", response_model=schemas.UserOut)
def update_user(user_id: int, payload: schemas.UserUpdate,
                current: models.User = Depends(require("users:manage")),
                db: Session = Depends(get_db)):
    user = _get_user_or_404(db, user_id)
    fields = payload.model_dump(exclude_unset=True)

    new_role = fields.get("role", user.role)
    new_active = fields.get("is_active", user.is_active)
    country_in = fields["country"] if "country" in fields else user.country
    new_country = _resolve_role_country(new_role, country_in)

    # Garde-fous : pas d'auto-rétrogradation et toujours au moins un admin actif.
    losing_admin = user.role == ADMIN and user.is_active and (
        new_role != ADMIN or not new_active)
    if losing_admin:
        if user.id == current.id:
            raise HTTPException(status_code=400, detail=(
                "Vous ne pouvez pas retirer votre propre rôle administrateur "
                "ni désactiver votre propre compte."))
        if _active_admin_count(db) <= 1:
            raise HTTPException(status_code=400, detail=_LAST_ADMIN)

    if "email" in fields and fields["email"] != user.email:
        if _email_taken(db, fields["email"], exclude_id=user.id):
            raise HTTPException(status_code=409, detail="Un compte existe déjà avec cet email")
        user.email = fields["email"]
    if "full_name" in fields:
        user.full_name = _clean_name(fields["full_name"])
    if fields.get("password"):
        _check_password(fields["password"])
        user.password_hash = hash_password(fields["password"])
        user.token_version += 1

    if user.is_active and not new_active:
        user.token_version += 1  # coupe immédiatement ses sessions
    user.role = new_role
    user.country = new_country
    user.is_active = new_active
    db.commit()
    db.refresh(user)
    return user


@users_router.delete("/{user_id}")
def delete_user(user_id: int, current: models.User = Depends(require("users:manage")),
                db: Session = Depends(get_db)):
    user = _get_user_or_404(db, user_id)
    if user.id == current.id:
        raise HTTPException(status_code=400,
                            detail="Vous ne pouvez pas supprimer votre propre compte.")
    if user.role == ADMIN and user.is_active and _active_admin_count(db) <= 1:
        raise HTTPException(status_code=400, detail=_LAST_ADMIN)
    db.delete(user)
    db.commit()
    return {"ok": True, "id": user_id}
