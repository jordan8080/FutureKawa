"""Schémas Pydantic des comptes — sérialisés en camelCase pour coller au front."""
import re
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic.alias_generators import to_camel

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class CamelModel(BaseModel):
    model_config = ConfigDict(
        alias_generator=to_camel,
        populate_by_name=True,
        from_attributes=True,
    )


def _normalize_email(value: str) -> str:
    value = (value or "").strip().lower()
    if not _EMAIL_RE.match(value):
        raise ValueError("Adresse email invalide")
    return value


class UserOut(CamelModel):
    id: int
    email: str
    full_name: str
    role: str
    country: Optional[str] = None
    is_active: bool
    created_at: datetime
    last_login_at: Optional[datetime] = None


class MeOut(UserOut):
    permissions: list[str]


class LoginIn(CamelModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return (v or "").strip().lower()


class TokenOut(CamelModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int
    user: MeOut


class UserCreate(CamelModel):
    email: str
    full_name: str = Field(min_length=1, max_length=120)
    role: str
    country: Optional[str] = None
    password: str

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return _normalize_email(v)


class UserUpdate(CamelModel):
    """Modification par un admin : seuls les champs fournis sont appliqués."""
    email: Optional[str] = None
    full_name: Optional[str] = Field(default=None, min_length=1, max_length=120)
    role: Optional[str] = None
    country: Optional[str] = None
    is_active: Optional[bool] = None
    password: Optional[str] = None

    @field_validator("email")
    @classmethod
    def _email(cls, v):
        return None if v is None else _normalize_email(v)


class ProfileUpdate(CamelModel):
    """Modification de son propre profil (ni rôle, ni pays, ni email)."""
    full_name: str = Field(min_length=1, max_length=120)


class PasswordChange(CamelModel):
    current_password: str
    new_password: str


class RoleOut(CamelModel):
    id: str
    label: str
    permissions: list[str]
