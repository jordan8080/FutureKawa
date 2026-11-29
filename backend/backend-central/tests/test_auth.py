"""Tests d'authentification et de profil (/api/auth)."""
from app import config, models, seed_users
from conftest import PASSWORD, auth, make_user


def _login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_login_ok_renvoie_jeton_et_permissions(client, db_session):
    make_user(db_session, email="admin@futurekawa.com", role="admin")

    resp = _login(client, "  ADMIN@futurekawa.com ")  # email normalisé

    assert resp.status_code == 200
    body = resp.json()
    assert body["tokenType"] == "bearer" and body["accessToken"]
    assert body["user"]["role"] == "admin"
    assert "users:manage" in body["user"]["permissions"]
    assert "passwordHash" not in body["user"]


def test_login_mauvais_mot_de_passe_401(client, db_session):
    make_user(db_session)
    resp = _login(client, "user@futurekawa.com", "Mauvais123")
    assert resp.status_code == 401
    assert resp.json()["message"] == "Email ou mot de passe incorrect"


def test_login_email_inconnu_meme_message(client, db_session):
    resp = _login(client, "inconnu@futurekawa.com")
    assert resp.status_code == 401
    assert resp.json()["message"] == "Email ou mot de passe incorrect"


def test_login_compte_desactive_refuse(client, db_session):
    make_user(db_session, is_active=False)
    assert _login(client, "user@futurekawa.com").status_code == 401


def test_verrouillage_apres_echecs_repetes(client, db_session):
    make_user(db_session)
    for _ in range(config.LOGIN_MAX_FAILURES):
        _login(client, "user@futurekawa.com", "Mauvais123")

    # Même le bon mot de passe est refusé pendant le verrouillage.
    resp = _login(client, "user@futurekawa.com")
    assert resp.status_code == 429


def test_me_sans_jeton_401(client, db_session):
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    assert resp.headers["www-authenticate"] == "Bearer"


def test_me_jeton_invalide_401(client, db_session):
    resp = client.get("/api/auth/me", headers={"Authorization": "Bearer pas-un-jwt"})
    assert resp.status_code == 401


def test_me_renvoie_profil(client, db_session):
    user = make_user(db_session, role="gestionnaire", country="brazil")
    resp = client.get("/api/auth/me", headers=auth(user))
    assert resp.status_code == 200
    body = resp.json()
    assert body["email"] == "user@futurekawa.com"
    assert body["country"] == "brazil"
    assert "lots:write" in body["permissions"]
    assert "users:manage" not in body["permissions"]


def test_desactivation_invalide_les_jetons_existants(client, db_session):
    user = make_user(db_session)
    headers = auth(user)
    user.is_active = False
    db_session.commit()
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_modifier_son_nom(client, db_session):
    user = make_user(db_session)
    resp = client.patch("/api/auth/me", json={"fullName": "  Nouveau Nom "},
                        headers=auth(user))
    assert resp.status_code == 200
    assert resp.json()["fullName"] == "Nouveau Nom"


def test_profil_ne_permet_pas_de_changer_son_role(client, db_session):
    user = make_user(db_session)
    client.patch("/api/auth/me", json={"fullName": "X", "role": "admin"}, headers=auth(user))
    db_session.refresh(user)
    assert user.role == "utilisateur"


def test_changement_mot_de_passe(client, db_session):
    user = make_user(db_session)
    old_headers = auth(user)

    resp = client.post("/api/auth/me/password",
                       json={"currentPassword": PASSWORD, "newPassword": "Nouveau456"},
                       headers=old_headers)

    assert resp.status_code == 200
    new_token = resp.json()["accessToken"]
    # L'ancienne session est invalidée, la nouvelle fonctionne.
    assert client.get("/api/auth/me", headers=old_headers).status_code == 401
    assert client.get("/api/auth/me",
                      headers={"Authorization": f"Bearer {new_token}"}).status_code == 200
    assert _login(client, "user@futurekawa.com", "Nouveau456").status_code == 200


def test_changement_mot_de_passe_actuel_incorrect(client, db_session):
    user = make_user(db_session)
    resp = client.post("/api/auth/me/password",
                       json={"currentPassword": "Faux12345", "newPassword": "Nouveau456"},
                       headers=auth(user))
    assert resp.status_code == 400


def test_changement_mot_de_passe_trop_faible(client, db_session):
    user = make_user(db_session)
    resp = client.post("/api/auth/me/password",
                       json={"currentPassword": PASSWORD, "newPassword": "court"},
                       headers=auth(user))
    assert resp.status_code == 422


def test_liste_des_roles(client, db_session):
    user = make_user(db_session)
    resp = client.get("/api/auth/roles", headers=auth(user))
    assert resp.status_code == 200
    assert [r["id"] for r in resp.json()] == ["admin", "gestionnaire", "utilisateur"]


# ─── Amorçage des comptes ────────────────────────────────────────────────────
def test_seed_cree_admin_puis_idempotent(db_session, monkeypatch):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "AdminPass123")
    monkeypatch.setattr(config, "SEED_DEMO_USERS", True)
    monkeypatch.setattr(config, "DEMO_PASSWORD", "DemoPass123")

    seed_users.run_user_seed(db_session)
    seed_users.run_user_seed(db_session)

    users = db_session.query(models.User).all()
    assert len(users) == 1 + len(seed_users.DEMO_USERS)
    roles = sorted(u.role for u in users)
    assert roles.count("admin") == 1 and roles.count("gestionnaire") == 3
    managers = {u.country for u in users if u.role == "gestionnaire"}
    assert managers == {"brazil", "ecuador", "colombia"}


def test_seed_sans_mot_de_passe_en_genere_un(db_session, monkeypatch, capsys):
    monkeypatch.setattr(config, "ADMIN_PASSWORD", "")
    monkeypatch.setattr(config, "SEED_DEMO_USERS", False)

    seed_users.run_user_seed(db_session)

    assert db_session.query(models.User).count() == 1
    assert "mot de passe généré" in capsys.readouterr().out
