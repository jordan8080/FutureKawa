"""Tests des permissions côté serveur sur les routes métier du central.

Les backends pays sont simulés (fixture `fake_countries`) : on vérifie que les
requêtes refusées ne sont JAMAIS relayées vers un pays.
"""
import pytest

from conftest import auth, make_user

LOT = {"warehouseId": "w-br-1", "country": "brazil", "exploitation": "Fazenda",
       "weight": 100, "variety": "Arabica", "grade": "Grade 1"}


@pytest.fixture()
def users(db_session):
    return {
        "admin": make_user(db_session, email="admin@fk.com", role="admin"),
        "gest_br": make_user(db_session, email="gest.br@fk.com", role="gestionnaire",
                             country="brazil"),
        "lecteur": make_user(db_session, email="lecteur@fk.com", role="utilisateur"),
    }


# ─── Authentification obligatoire ────────────────────────────────────────────
@pytest.mark.parametrize("method,path", [
    ("GET", "/api/lots"), ("GET", "/api/alerts"), ("GET", "/api/dashboard"),
    ("GET", "/api/countries"), ("GET", "/api/sensors/current"),
    ("GET", "/api/warehouses"), ("POST", "/api/lots"), ("DELETE", "/api/lots/FK-BR-1"),
    ("POST", "/api/alerts/BR-AL-1/resolve"), ("POST", "/api/countries"),
])
def test_routes_metier_exigent_une_session(client, fake_countries, method, path):
    resp = client.request(method, path, json={})
    assert resp.status_code == 401
    assert fake_countries.calls == []


def test_health_reste_publique(client):
    assert client.get("/api/health").status_code == 200


def test_tous_les_roles_peuvent_lire(client, fake_countries, users):
    for user in users.values():
        assert client.get("/api/lots", headers=auth(user)).status_code == 200
        assert client.get("/api/alerts", headers=auth(user)).status_code == 200


# ─── Utilisateur : lecture seule ─────────────────────────────────────────────
@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/lots", LOT),
    ("PATCH", "/api/lots/FK-BR-SP-001/status", {"status": "expedie"}),
    ("DELETE", "/api/lots/FK-BR-SP-001", None),
    ("POST", "/api/warehouses", {"name": "W", "location": "L", "exploitation": "E",
                                 "country": "brazil"}),
    ("DELETE", "/api/warehouses/w-br-1", None),
    ("POST", "/api/alerts/BR-AL-1234/resolve", None),
    ("POST", "/api/countries", {"id": "peru", "name": "Pérou", "code": "PE",
                                "url": "http://x"}),
    ("DELETE", "/api/countries/brazil", None),
])
def test_utilisateur_ne_peut_rien_modifier(client, fake_countries, users, method, path, body):
    resp = client.request(method, path, json=body, headers=auth(users["lecteur"]))
    assert resp.status_code == 403
    assert fake_countries.calls == []


# ─── Gestionnaire : écriture limitée à son pays ──────────────────────────────
@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/lots", LOT),
    ("PATCH", "/api/lots/FK-BR-SP-001/status", {"status": "expedie"}),
    ("DELETE", "/api/lots/FK-BR-SP-001", None),
    ("POST", "/api/warehouses", {"name": "W", "location": "L", "exploitation": "E",
                                 "country": "brazil"}),
    ("DELETE", "/api/warehouses/w-br-9", None),
    ("POST", "/api/alerts/BR-AL-1234/resolve", None),
])
def test_gestionnaire_peut_agir_sur_son_pays(client, fake_countries, users, method, path,
                                             body):
    resp = client.request(method, path, json=body, headers=auth(users["gest_br"]))
    assert resp.status_code in (200, 201)
    assert [c[0] for c in fake_countries.calls] == ["brazil"]


@pytest.mark.parametrize("method,path,body", [
    ("POST", "/api/lots", {**LOT, "warehouseId": "w-ec-1", "country": "ecuador"}),
    ("PATCH", "/api/lots/FK-EC-QT-001/status", {"status": "expedie"}),
    ("DELETE", "/api/lots/FK-CO-BG-001", None),
    ("POST", "/api/warehouses", {"name": "W", "location": "L", "exploitation": "E",
                                 "country": "colombia"}),
    ("DELETE", "/api/warehouses/w-ec-1", None),
    ("POST", "/api/alerts/EC-AL-1234/resolve", None),
])
def test_gestionnaire_refuse_hors_de_son_pays(client, fake_countries, users, method, path,
                                              body):
    resp = client.request(method, path, json=body, headers=auth(users["gest_br"]))
    assert resp.status_code == 403
    assert fake_countries.calls == []


def test_gestionnaire_ne_peut_pas_viser_un_entrepot_etranger(client, fake_countries, users):
    """Déclarer son pays mais viser l'entrepôt d'un autre pays est refusé."""
    body = {**LOT, "warehouseId": "w-ec-1", "country": "brazil"}
    resp = client.post("/api/lots", json=body, headers=auth(users["gest_br"]))
    assert resp.status_code == 400
    assert fake_countries.calls == []


def test_gestionnaire_ne_gere_pas_le_registre_des_pays(client, fake_countries, users):
    resp = client.delete("/api/countries/brazil", headers=auth(users["gest_br"]))
    assert resp.status_code == 403


# ─── Admin : tous les pays ───────────────────────────────────────────────────
def test_admin_agit_sur_tous_les_pays(client, fake_countries, users):
    h = auth(users["admin"])
    assert client.post("/api/alerts/EC-AL-1/resolve", headers=h).status_code == 200
    assert client.delete("/api/lots/FK-CO-BG-001", headers=h).status_code == 200
    assert [c[0] for c in fake_countries.calls] == ["ecuador", "colombia"]


def test_admin_gere_le_registre_des_pays(client, fake_countries, users):
    from app.config import COUNTRIES
    h = auth(users["admin"])
    resp = client.post("/api/countries", json={"id": "peru", "name": "Pérou", "code": "PE",
                                               "url": "http://backend-peru:8000"}, headers=h)
    try:
        assert resp.status_code == 201
        assert client.delete("/api/countries/peru", headers=h).status_code == 200
    finally:
        COUNTRIES.pop("peru", None)


# ─── Relais vers les pays ────────────────────────────────────────────────────
def test_jeton_interne_envoye_aux_backends_pays():
    from app import country_client
    assert country_client._internal_headers() == {"X-Internal-Token": "jeton-interne-test"}


def test_refus_du_backend_pays_ne_deconnecte_pas_l_utilisateur(client, fake_countries,
                                                               users):
    """Un 401 du backend pays (jeton interne) devient 502, pas un 401 de session."""
    fake_countries.responses[("DELETE", "/lots/FK-BR-SP-001")] = (401, {"detail": "x"})
    resp = client.delete("/api/lots/FK-BR-SP-001", headers=auth(users["admin"]))
    assert resp.status_code == 502


def test_historique_des_envois_d_une_alerte(client, fake_countries, users):
    fake_countries.responses[("GET", "/alerts/BR-AL-1/notifications")] = (
        200, [{"alertId": "BR-AL-1", "recipient": "c.oliveira@futurekawa.com",
               "status": "sent"}])
    resp = client.get("/api/alerts/BR-AL-1/notifications", headers=auth(users["lecteur"]))
    assert resp.status_code == 200
    assert resp.json()[0]["status"] == "sent"
