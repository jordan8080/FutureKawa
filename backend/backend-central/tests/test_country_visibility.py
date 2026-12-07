"""Visibilité par pays : un gestionnaire ne LIT que son pays, l'admin lit tout.

Les backends pays sont simulés (`fake_countries`) : on vérifie quels pays sont
réellement interrogés, et qu'un accès refusé n'est jamais relayé.
"""
import pytest

from app import simulator_client
from conftest import auth, make_user


@pytest.fixture()
def users(db_session):
    return {
        "admin": make_user(db_session, email="admin@fk.com", role="admin"),
        "gest_br": make_user(db_session, email="gest.br@fk.com", role="gestionnaire",
                             country="brazil"),
        "lecteur": make_user(db_session, email="lecteur@fk.com", role="utilisateur"),
        "lecteur_co": make_user(db_session, email="lecteur.co@fk.com", role="utilisateur",
                                country="colombia"),
    }


def _countries_called(fake):
    return sorted({c[0] for c in fake.calls})


# ─── Listes consolidées : seuls les pays visibles sont interrogés ────────────
@pytest.mark.parametrize("path", [
    "/api/lots", "/api/warehouses", "/api/alerts", "/api/alerts/count",
    "/api/sensors/current", "/api/dashboard",
])
def test_gestionnaire_ne_consolide_que_son_pays(client, fake_countries, users, path):
    resp = client.get(path, headers=auth(users["gest_br"]))
    assert resp.status_code == 200
    assert _countries_called(fake_countries) == ["brazil"]


@pytest.mark.parametrize("path", ["/api/lots", "/api/alerts", "/api/dashboard"])
def test_admin_consolide_tous_les_pays(client, fake_countries, users, path):
    assert client.get(path, headers=auth(users["admin"])).status_code == 200
    assert _countries_called(fake_countries) == ["brazil", "colombia", "ecuador"]


def test_utilisateur_du_siege_voit_tous_les_pays(client, fake_countries, users):
    assert client.get("/api/lots", headers=auth(users["lecteur"])).status_code == 200
    assert _countries_called(fake_countries) == ["brazil", "colombia", "ecuador"]


def test_utilisateur_rattache_ne_voit_que_son_pays(client, fake_countries, users):
    assert client.get("/api/lots", headers=auth(users["lecteur_co"])).status_code == 200
    assert _countries_called(fake_countries) == ["colombia"]


def test_liste_des_pays_filtree(client, fake_countries, users):
    ids = [c["id"] for c in client.get("/api/countries",
                                       headers=auth(users["gest_br"])).json()]
    assert ids == ["brazil"]
    ids = [c["id"] for c in client.get("/api/countries",
                                       headers=auth(users["admin"])).json()]
    assert sorted(ids) == ["brazil", "colombia", "ecuador"]


# ─── Accès direct à un autre pays : 403, rien n'est relayé ───────────────────
@pytest.mark.parametrize("path", [
    "/api/countries/ecuador/lots", "/api/countries/ecuador/warehouses",
    "/api/countries/ecuador/kpis", "/api/countries/ecuador/fifo",
    "/api/countries/ecuador/sensors/latest", "/api/alerts?country=ecuador",
    "/api/lots/FK-EC-QT-001", "/api/warehouses/w-ec-1", "/api/warehouses/w-ec-1/lots",
    "/api/warehouses/w-ec-1/sensors", "/api/alerts/EC-AL-1234/notifications",
])
def test_gestionnaire_ne_lit_pas_un_autre_pays(client, fake_countries, users, path):
    resp = client.get(path, headers=auth(users["gest_br"]))
    assert resp.status_code == 403
    assert fake_countries.calls == []


@pytest.mark.parametrize("path", [
    "/api/countries/brazil/lots", "/api/warehouses/w-br-1", "/api/lots/FK-BR-SP-001",
    "/api/alerts?country=brazil",
])
def test_gestionnaire_lit_son_pays(client, fake_countries, users, path):
    assert client.get(path, headers=auth(users["gest_br"])).status_code == 200
    assert _countries_called(fake_countries) == ["brazil"]


# ─── Simulation IoT (admin uniquement) ───────────────────────────────────────
class FakeSimulator:
    def __init__(self):
        self.modes = {"brazil": "normal", "ecuador": "normal", "colombia": "normal"}
        self.set_calls = []
        self.injections = []

    async def get_status(self):
        return {"interval": 10, "modes": list(simulator_client.MODES),
                "countries": {c: {"mode": m, "warehouses": []} for c, m in self.modes.items()}}

    async def set_mode(self, mode, countries):
        self.set_calls.append((mode, list(countries)))
        for c in countries:
            self.modes[c] = mode

    async def inject(self, warehouse_id, kind):
        self.injections.append((warehouse_id, kind))
        return {"warehouseId": warehouse_id, "temperature": 40.0, "humidity": 55.0,
                "anomaly": True}


@pytest.fixture()
def fake_sim(monkeypatch):
    fake = FakeSimulator()
    monkeypatch.setattr(simulator_client, "get_status", fake.get_status)
    monkeypatch.setattr(simulator_client, "set_mode", fake.set_mode)
    monkeypatch.setattr(simulator_client, "inject", fake.inject)
    return fake


def test_simulation_exige_une_session(client, fake_sim):
    assert client.get("/api/simulation").status_code == 401
    assert client.post("/api/simulation", json={"mode": "anomalies"}).status_code == 401
    assert client.post("/api/simulation/test-alert",
                       json={"type": "temperature_high", "warehouseId": "w-br-1"}
                       ).status_code == 401
    assert fake_sim.set_calls == [] and fake_sim.injections == []


@pytest.mark.parametrize("role", ["gest_br", "lecteur"])
def test_seul_l_admin_pilote_la_simulation(client, fake_countries, fake_sim, users, role):
    h = auth(users[role])
    assert client.get("/api/simulation", headers=h).status_code == 403
    assert client.post("/api/simulation", json={"mode": "anomalies", "country": "brazil"},
                       headers=h).status_code == 403
    assert client.post("/api/simulation/test-alert",
                       json={"type": "temperature_high", "warehouseId": "w-br-1"},
                       headers=h).status_code == 403
    assert fake_sim.set_calls == [] and fake_sim.injections == []
    assert fake_countries.calls == []


def test_admin_voit_tous_les_pays(client, fake_sim, users):
    resp = client.get("/api/simulation", headers=auth(users["admin"]))
    assert resp.status_code == 200
    assert sorted(resp.json()["countries"]) == ["brazil", "colombia", "ecuador"]


def test_admin_pilote_tous_les_pays(client, fake_sim, users):
    resp = client.post("/api/simulation", json={"mode": "anomalies"},
                       headers=auth(users["admin"]))
    assert resp.status_code == 200
    assert fake_sim.set_calls == [("anomalies", ["brazil", "ecuador", "colombia"])]
    assert {c["mode"] for c in resp.json()["countries"].values()} == {"anomalies"}


def test_admin_pilote_un_pays(client, fake_sim, users):
    resp = client.post("/api/simulation", json={"mode": "pause", "country": "ecuador"},
                       headers=auth(users["admin"]))
    assert resp.status_code == 200
    assert fake_sim.set_calls == [("pause", ["ecuador"])]


def test_mode_invalide_refuse(client, fake_sim, users):
    resp = client.post("/api/simulation", json={"mode": "chaos"},
                       headers=auth(users["admin"]))
    assert resp.status_code == 400
    assert fake_sim.set_calls == []


# ─── Tests d'alerte ciblés ───────────────────────────────────────────────────
@pytest.mark.parametrize("kind", ["temperature_high", "temperature_low",
                                  "humidity_high", "humidity_low"])
def test_test_alerte_mesure_publie_une_mesure(client, fake_countries, fake_sim, users, kind):
    resp = client.post("/api/simulation/test-alert",
                       json={"type": kind, "warehouseId": "w-ec-1"},
                       headers=auth(users["admin"]))
    assert resp.status_code == 200
    body = resp.json()
    assert body["country"] == "ecuador" and body["alreadyActive"] is False
    assert fake_sim.injections == [("w-ec-1", kind)]


def test_test_alerte_signale_une_alerte_deja_active(client, fake_countries, fake_sim, users):
    fake_countries.responses[("GET", "/alerts")] = (
        200, [{"id": "BR-AL-1", "warehouseId": "w-br-1", "type": "temperature"}])
    resp = client.post("/api/simulation/test-alert",
                       json={"type": "temperature_high", "warehouseId": "w-br-1"},
                       headers=auth(users["admin"]))
    assert resp.json()["alreadyActive"] is True
    assert fake_sim.injections == [("w-br-1", "temperature_high")]


def test_test_alerte_lot_perime_passe_par_le_backend_pays(client, fake_countries, fake_sim,
                                                         users):
    fake_countries.responses[("POST", "/simulation/expired-lot")] = (
        201, {"id": "FK-CO-TEST-AB12", "status": "perime"})
    resp = client.post("/api/simulation/test-alert",
                       json={"type": "lot_age", "warehouseId": "w-co-2"},
                       headers=auth(users["admin"]))
    assert resp.status_code == 200
    assert resp.json()["lotId"] == "FK-CO-TEST-AB12"
    assert fake_countries.calls == [("colombia", "POST", "/simulation/expired-lot",
                                     {"warehouseId": "w-co-2"})]
    assert fake_sim.injections == []


@pytest.mark.parametrize("body", [
    {"type": "seisme", "warehouseId": "w-br-1"},
    {"type": "temperature_high", "warehouseId": "w-xx-1"},
])
def test_test_alerte_parametres_invalides(client, fake_countries, fake_sim, users, body):
    resp = client.post("/api/simulation/test-alert", json=body, headers=auth(users["admin"]))
    assert resp.status_code == 400
    assert fake_sim.injections == [] and fake_countries.calls == []
