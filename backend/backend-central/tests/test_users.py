"""Tests de l'administration des utilisateurs (/api/users) — réservée aux admins."""
import pytest

from app import models
from conftest import PASSWORD, auth, make_user


@pytest.fixture()
def admin(db_session):
    return make_user(db_session, email="admin@futurekawa.com", role="admin")


NEW_MANAGER = {"email": "Gest@FutureKawa.com", "fullName": "Gestionnaire Brésil",
               "role": "gestionnaire", "country": "brazil", "password": "Gestion123"}


# ─── Contrôle d'accès ────────────────────────────────────────────────────────
@pytest.mark.parametrize("role,country", [("gestionnaire", "brazil"), ("utilisateur", None)])
def test_non_admin_ne_peut_pas_gerer_les_utilisateurs(client, db_session, role, country):
    user = make_user(db_session, role=role, country=country)
    h = auth(user)
    assert client.get("/api/users", headers=h).status_code == 403
    assert client.post("/api/users", json=NEW_MANAGER, headers=h).status_code == 403
    assert client.patch(f"/api/users/{user.id}", json={"role": "admin"},
                        headers=h).status_code == 403
    assert client.delete(f"/api/users/{user.id}", headers=h).status_code == 403
    db_session.refresh(user)
    assert user.role == role  # aucune élévation de privilège


def test_sans_authentification_401(client, db_session):
    assert client.get("/api/users").status_code == 401


# ─── CRUD ────────────────────────────────────────────────────────────────────
def test_admin_cree_un_gestionnaire(client, db_session, admin):
    resp = client.post("/api/users", json=NEW_MANAGER, headers=auth(admin))
    assert resp.status_code == 201
    body = resp.json()
    assert body["email"] == "gest@futurekawa.com"
    assert body["role"] == "gestionnaire" and body["country"] == "brazil"
    assert "password" not in body and "passwordHash" not in body
    # Le nouveau compte peut se connecter.
    login = client.post("/api/auth/login",
                        json={"email": "gest@futurekawa.com", "password": "Gestion123"})
    assert login.status_code == 200


def test_email_en_double_409(client, db_session, admin):
    client.post("/api/users", json=NEW_MANAGER, headers=auth(admin))
    resp = client.post("/api/users", json={**NEW_MANAGER, "email": "gest@futurekawa.com"},
                       headers=auth(admin))
    assert resp.status_code == 409


@pytest.mark.parametrize("override,fragment", [
    ({"role": "superuser"}, "Rôle invalide"),
    ({"country": None}, "rattaché à un pays"),
    ({"country": "france"}, "Pays inconnu"),
    ({"password": "court"}, "au moins 8"),
    ({"password": "sanschiffre"}, "une lettre et un chiffre"),
    ({"email": "pas-un-email"}, "email"),
    ({"fullName": "   "}, "nom complet"),
])
def test_validation_creation(client, db_session, admin, override, fragment):
    resp = client.post("/api/users", json={**NEW_MANAGER, **override}, headers=auth(admin))
    assert resp.status_code == 422
    assert fragment.lower() in resp.json()["message"].lower()


def test_pays_ignore_pour_un_utilisateur_simple(client, db_session, admin):
    resp = client.post("/api/users", json={**NEW_MANAGER, "role": "utilisateur"},
                       headers=auth(admin))
    assert resp.status_code == 201
    assert resp.json()["country"] is None


def test_liste_et_detail(client, db_session, admin):
    other = make_user(db_session)
    resp = client.get("/api/users", headers=auth(admin))
    assert resp.status_code == 200
    assert [u["email"] for u in resp.json()] == ["admin@futurekawa.com", "user@futurekawa.com"]
    assert client.get(f"/api/users/{other.id}", headers=auth(admin)).status_code == 200
    assert client.get("/api/users/9999", headers=auth(admin)).status_code == 404


def test_admin_change_role_et_pays(client, db_session, admin):
    user = make_user(db_session)
    resp = client.patch(f"/api/users/{user.id}",
                        json={"role": "gestionnaire", "country": "ecuador"},
                        headers=auth(admin))
    assert resp.status_code == 200
    assert resp.json()["role"] == "gestionnaire" and resp.json()["country"] == "ecuador"

    # Repassé en utilisateur : le pays est retiré.
    resp = client.patch(f"/api/users/{user.id}", json={"role": "utilisateur"},
                        headers=auth(admin))
    assert resp.json()["country"] is None


def test_promotion_gestionnaire_sans_pays_refusee(client, db_session, admin):
    user = make_user(db_session)
    resp = client.patch(f"/api/users/{user.id}", json={"role": "gestionnaire"},
                        headers=auth(admin))
    assert resp.status_code == 422


def test_changement_de_role_effet_immediat(client, db_session, admin):
    """Le rôle est relu en base : un jeton émis avant la rétrogradation perd ses droits."""
    other_admin = make_user(db_session, email="admin2@futurekawa.com", role="admin")
    headers = auth(other_admin)
    assert client.get("/api/users", headers=headers).status_code == 200

    client.patch(f"/api/users/{other_admin.id}", json={"role": "utilisateur"},
                 headers=auth(admin))

    assert client.get("/api/users", headers=headers).status_code == 403


def test_desactivation_coupe_les_sessions(client, db_session, admin):
    user = make_user(db_session)
    headers = auth(user)
    resp = client.patch(f"/api/users/{user.id}", json={"isActive": False}, headers=auth(admin))
    assert resp.status_code == 200 and resp.json()["isActive"] is False
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_reinitialisation_mot_de_passe_par_admin(client, db_session, admin):
    user = make_user(db_session)
    client.patch(f"/api/users/{user.id}", json={"password": "Reinit789"}, headers=auth(admin))
    assert client.post("/api/auth/login", json={"email": user.email, "password": PASSWORD}
                       ).status_code == 401
    assert client.post("/api/auth/login", json={"email": user.email, "password": "Reinit789"}
                       ).status_code == 200


def test_changement_email_vers_email_existant_409(client, db_session, admin):
    user = make_user(db_session)
    resp = client.patch(f"/api/users/{user.id}", json={"email": "ADMIN@futurekawa.com"},
                        headers=auth(admin))
    assert resp.status_code == 409


def test_supprimer_un_utilisateur(client, db_session, admin):
    user = make_user(db_session)
    resp = client.delete(f"/api/users/{user.id}", headers=auth(admin))
    assert resp.status_code == 200
    assert db_session.get(models.User, user.id) is None


# ─── Garde-fous anti-verrouillage ────────────────────────────────────────────
def test_admin_ne_peut_pas_se_retrograder(client, db_session, admin):
    make_user(db_session, email="admin2@futurekawa.com", role="admin")
    resp = client.patch(f"/api/users/{admin.id}", json={"role": "utilisateur"},
                        headers=auth(admin))
    assert resp.status_code == 400


def test_admin_ne_peut_pas_se_desactiver(client, db_session, admin):
    resp = client.patch(f"/api/users/{admin.id}", json={"isActive": False}, headers=auth(admin))
    assert resp.status_code == 400


def test_admin_ne_peut_pas_se_supprimer(client, db_session, admin):
    assert client.delete(f"/api/users/{admin.id}", headers=auth(admin)).status_code == 400


def test_il_reste_toujours_un_admin_actif(client, db_session, admin):
    """Un admin peut en rétrograder un autre, tant qu'il en reste un actif."""
    other = make_user(db_session, email="admin2@futurekawa.com", role="admin")
    assert client.patch(f"/api/users/{other.id}", json={"role": "utilisateur"},
                        headers=auth(admin)).status_code == 200
    db_session.refresh(admin)
    assert admin.role == "admin" and admin.is_active
