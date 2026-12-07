"""Backend CENTRAL (siège). Consolide les 3 backends pays + gère les utilisateurs.

Le frontend parle UNIQUEMENT à ce service. Toutes les routes sont préfixées /api.
Sa base ne contient que les comptes utilisateurs ; les données métier restent
dans les bases pays. Chaque route vérifie l'authentification et les permissions
du rôle (cf. permissions.py) AVANT de relayer la requête vers un pays.

Lecture : un gestionnaire (ou un utilisateur rattaché à un pays) ne voit que son
pays ; l'admin voit tout. Les listes consolidées n'interrogent que les pays
visibles et l'accès direct à un autre pays renvoie 403.
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import config, simulator_client
from . import country_client as cc
from .config import CORS_ORIGINS, COUNTRIES
from .database import SessionLocal, ensure_database, init_db
from .models import User
from .permissions import can_view_country, ensure_country_scope, require, visible_countries
from .seed_users import run_user_seed
from .users import auth_router, users_router


def _startup():
    ensure_database()
    init_db()
    db = SessionLocal()
    try:
        run_user_seed(db)
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _startup()
    yield
    await cc.close_client()
    await simulator_client.close_client()


app = FastAPI(title="FutureKawa — Backend Central", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    # Le front lit `err.message` → on aligne le format des erreurs.
    return JSONResponse(status_code=exc.status_code, content={"message": exc.detail},
                        headers=getattr(exc, "headers", None))


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    first = exc.errors()[0] if exc.errors() else {}
    field = ".".join(str(p) for p in first.get("loc", [])[1:])
    msg = first.get("msg", "Données invalides").removeprefix("Value error, ")
    return JSONResponse(status_code=422,
                        content={"message": f"{field} : {msg}" if field else msg})


app.include_router(auth_router)
app.include_router(users_router)

# Raccourcis des dépendances d'autorisation.
READ = require("data:read")
LOTS_WRITE = require("lots:write")
WAREHOUSES_WRITE = require("warehouses:write")
ALERTS_RESOLVE = require("alerts:resolve")
SIMULATION_MANAGE = require("simulation:manage")
COUNTRIES_MANAGE = Depends(require("countries:manage"))


def _require_country(country: str):
    if country not in COUNTRIES:
        raise HTTPException(status_code=404, detail=f"Pays inconnu: {country}")


def _visible(user: User) -> list[str]:
    return visible_countries(user, COUNTRIES)


def _ensure_visible(user: User, country: str | None):
    """403 si l'utilisateur n'a pas le droit de lire ce pays."""
    if country is not None and not can_view_country(user, country, COUNTRIES):
        raise HTTPException(status_code=403,
                            detail="Accès limité au pays auquel vous êtes rattaché")


def _ensure_visible_id(user: User, identifier: str):
    _ensure_visible(user, cc.country_from_id(identifier))


async def _route_by_id(identifier: str, method: str, path: str, *, json=None):
    """Route une requête vers le bon pays d'après l'id ; 404 si introuvable."""
    country = cc.country_from_id(identifier)
    if country is None:
        raise HTTPException(status_code=404, detail=f"Ressource introuvable: {identifier}")
    status, data = await cc.call(country, method, path, json=json)
    _raise_for_country_error(status, data)
    return data


def _raise_for_country_error(status: int, data):
    if status in (401, 403):
        # Refus du backend pays = jeton interne mal configuré, pas une erreur
        # de session de l'utilisateur (sinon le front le déconnecterait).
        raise HTTPException(status_code=502, detail="Backend pays : accès interne refusé")
    if status >= 400:
        raise HTTPException(status_code=status, detail=(data or {}).get("detail", "Erreur"))


def _scope_by_id(user: User, permission: str, identifier: str) -> None:
    """Contrôle de portée pays (gestionnaire) pour une ressource désignée par id."""
    ensure_country_scope(user, permission, cc.country_from_id(identifier))


@app.get("/api/health")
async def health():
    return {"status": "ok", "service": "central"}


@app.get("/api/countries")
async def list_countries(user: User = Depends(READ)):
    visible = set(_visible(user))
    return [{k: v for k, v in c.items() if k != "url"}
            for cid, c in COUNTRIES.items() if cid in visible]


@app.post("/api/countries", status_code=201, dependencies=[COUNTRIES_MANAGE])
async def add_country(request: Request):
    """Enregistre un pays dans le routage central (registre en mémoire).

    Limite : n'instancie PAS de backend/base/broker — l'`url` doit pointer vers
    un backend pays déjà déployé. La suppression retire seulement du routage.
    """
    body = await request.json()
    missing = [f for f in ("id", "name", "code", "url") if not body.get(f)]
    if missing:
        raise HTTPException(status_code=400, detail=f"Champs manquants: {missing}")
    if body["id"] in COUNTRIES:
        raise HTTPException(status_code=409, detail="Pays déjà enregistré")
    country = {
        "id": body["id"], "name": body["name"], "code": body["code"].upper(),
        "emoji": body.get("emoji", "🏳️"), "url": body["url"],
    }
    config.add_country(country)
    return {k: v for k, v in country.items() if k != "url"}


@app.delete("/api/countries/{country_id}", dependencies=[COUNTRIES_MANAGE])
async def remove_country(country_id: str):
    if country_id not in COUNTRIES:
        raise HTTPException(status_code=404, detail="Pays inconnu")
    config.remove_country(country_id)
    return {"ok": True, "id": country_id}


# ─── Lots ─────────────────────────────────────────────────────────────────────
@app.get("/api/lots")
async def all_lots(user: User = Depends(READ)):
    lots = await cc.fan_out_concat("/lots", countries=_visible(user))
    return sorted(lots, key=lambda lot: lot.get("storedAt") or "")  # FIFO global


@app.get("/api/countries/{country}/lots")
async def country_lots(country: str, user: User = Depends(READ)):
    _require_country(country)
    _ensure_visible(user, country)
    return await cc.get(country, "/lots")


@app.get("/api/warehouses/{warehouse_id}/lots")
async def warehouse_lots(warehouse_id: str, user: User = Depends(READ)):
    _ensure_visible_id(user, warehouse_id)
    return await _route_by_id(warehouse_id, "GET", f"/warehouses/{warehouse_id}/lots")


@app.get("/api/lots/{lot_id}")
async def lot_detail(lot_id: str, user: User = Depends(READ)):
    country = cc.country_from_id(lot_id)
    if country is None:
        return None
    _ensure_visible(user, country)
    return await cc.get(country, f"/lots/{lot_id}")


@app.post("/api/lots", status_code=201)
async def create_lot(request: Request, user: User = Depends(LOTS_WRITE)):
    body = await request.json()
    country = body.get("country") or cc.country_from_id(body.get("warehouseId", ""))
    if country not in COUNTRIES:
        raise HTTPException(status_code=400, detail="Pays manquant ou invalide")
    ensure_country_scope(user, "lots:write", country)
    # L'entrepôt doit appartenir au même pays (sinon un gestionnaire pourrait
    # viser un entrepôt étranger en déclarant son propre pays).
    wh_country = cc.country_from_id(body.get("warehouseId", ""))
    if wh_country is not None and wh_country != country:
        raise HTTPException(status_code=400, detail="L'entrepôt n'appartient pas à ce pays")
    status, data = await cc.call(country, "POST", "/lots", json=body)
    _raise_for_country_error(status, data)
    return data


@app.patch("/api/lots/{lot_id}/status")
async def update_lot_status(lot_id: str, request: Request,
                            user: User = Depends(LOTS_WRITE)):
    _scope_by_id(user, "lots:write", lot_id)
    body = await request.json()
    return await _route_by_id(lot_id, "PATCH", f"/lots/{lot_id}/status", json=body)


@app.delete("/api/lots/{lot_id}")
async def delete_lot(lot_id: str, user: User = Depends(LOTS_WRITE)):
    _scope_by_id(user, "lots:write", lot_id)
    return await _route_by_id(lot_id, "DELETE", f"/lots/{lot_id}")


# ─── Capteurs ─────────────────────────────────────────────────────────────────
@app.get("/api/warehouses/{warehouse_id}/sensors")
async def warehouse_sensors(warehouse_id: str, limit: int | None = None,
                            user: User = Depends(READ)):
    country = cc.country_from_id(warehouse_id)
    if country is None:
        return []
    _ensure_visible(user, country)
    params = {"limit": limit} if limit else None
    return await cc.get(country, f"/warehouses/{warehouse_id}/sensors", params=params)


@app.get("/api/countries/{country}/sensors/latest")
async def country_sensors_latest(country: str, user: User = Depends(READ)):
    _require_country(country)
    _ensure_visible(user, country)
    return await cc.get(country, "/sensors/latest")


@app.get("/api/sensors/current")
async def sensors_current(user: User = Depends(READ)):
    return await cc.fan_out_concat("/sensors/current", countries=_visible(user))


# ─── Entrepôts ────────────────────────────────────────────────────────────────
@app.get("/api/warehouses")
async def all_warehouses(user: User = Depends(READ)):
    return await cc.fan_out_concat("/warehouses", countries=_visible(user))


@app.get("/api/countries/{country}/warehouses")
async def country_warehouses(country: str, user: User = Depends(READ)):
    _require_country(country)
    _ensure_visible(user, country)
    return await cc.get(country, "/warehouses")


@app.post("/api/warehouses", status_code=201)
async def create_warehouse(request: Request, user: User = Depends(WAREHOUSES_WRITE)):
    body = await request.json()
    country = body.get("country") or cc.country_from_id(body.get("id", ""))
    if country not in COUNTRIES:
        raise HTTPException(status_code=400, detail="Pays manquant ou invalide")
    ensure_country_scope(user, "warehouses:write", country)
    status, data = await cc.call(country, "POST", "/warehouses", json=body)
    _raise_for_country_error(status, data)
    return data


@app.get("/api/warehouses/{warehouse_id}")
async def warehouse_detail(warehouse_id: str, user: User = Depends(READ)):
    country = cc.country_from_id(warehouse_id)
    if country is None:
        return None
    _ensure_visible(user, country)
    return await cc.get(country, f"/warehouses/{warehouse_id}")


@app.delete("/api/warehouses/{warehouse_id}")
async def delete_warehouse(warehouse_id: str, user: User = Depends(WAREHOUSES_WRITE)):
    _scope_by_id(user, "warehouses:write", warehouse_id)
    return await _route_by_id(warehouse_id, "DELETE", f"/warehouses/{warehouse_id}")


# ─── Alertes ──────────────────────────────────────────────────────────────────
@app.get("/api/alerts")
async def all_alerts(country: str | None = None, type: str | None = None,
                     status: str | None = None, user: User = Depends(READ)):
    params = {k: v for k, v in {"type": type, "status": status}.items() if v}
    if country and country != "all":
        _require_country(country)
        _ensure_visible(user, country)
        alerts = await cc.get(country, "/alerts", params=params) or []
    else:
        alerts = await cc.fan_out_concat("/alerts", params=params, countries=_visible(user))
    return sorted(alerts, key=lambda a: a.get("createdAt") or "", reverse=True)


@app.get("/api/alerts/count")
async def alerts_count(user: User = Depends(READ)):
    active = total = 0
    for data in await cc.fan_out("GET", "/alerts/count", countries=_visible(user)):
        active += (data or {}).get("active", 0)
        total += (data or {}).get("total", 0)
    return {"active": active, "total": total}


@app.post("/api/alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: str, user: User = Depends(ALERTS_RESOLVE)):
    _scope_by_id(user, "alerts:resolve", alert_id)
    return await _route_by_id(alert_id, "POST", f"/alerts/{alert_id}/resolve")


@app.get("/api/alerts/{alert_id}/notifications")
async def alert_notifications(alert_id: str, user: User = Depends(READ)):
    """Historique des envois d'email (anti-duplication : un envoi par destinataire)."""
    _ensure_visible_id(user, alert_id)
    return await _route_by_id(alert_id, "GET", f"/alerts/{alert_id}/notifications")


# ─── Consolidation / KPIs ─────────────────────────────────────────────────────
@app.get("/api/dashboard")
async def dashboard(user: User = Depends(READ)):
    per_country = []
    totals = {"totalLots": 0, "conformeLots": 0, "perimeLots": 0, "activeAlerts": 0}
    for data in await cc.fan_out("GET", "/kpis", countries=_visible(user)):
        if not data:
            continue
        per_country.append(data)
        for k in totals:
            totals[k] += data.get(k, 0)
    totals["conformePct"] = (
        round(totals["conformeLots"] / totals["totalLots"] * 100)
        if totals["totalLots"] else 100
    )
    return {"totals": totals, "countries": per_country}


@app.get("/api/countries/{country}/kpis")
async def country_kpis(country: str, user: User = Depends(READ)):
    _require_country(country)
    _ensure_visible(user, country)
    return await cc.get(country, "/kpis")


@app.get("/api/countries/{country}/fifo")
async def country_fifo(country: str, limit: int = 10, user: User = Depends(READ)):
    _require_country(country)
    _ensure_visible(user, country)
    return await cc.get(country, "/fifo", params={"limit": limit})


# ─── Simulation IoT (admin uniquement) ────────────────────────────────────────
SIMULATION = Depends(SIMULATION_MANAGE)


@app.get("/api/simulation", dependencies=[SIMULATION])
async def simulation_status():
    return await simulator_client.get_status()


@app.post("/api/simulation", dependencies=[SIMULATION])
async def simulation_set_mode(request: Request):
    """Change le mode du simulateur : {"mode": "normal|anomalies|pause", "country": ...}.

    `country` absent ou "all" = tous les pays.
    """
    body = await request.json()
    mode = body.get("mode")
    if mode not in simulator_client.MODES:
        raise HTTPException(status_code=400,
                            detail=f"Mode invalide (attendu : {', '.join(simulator_client.MODES)})")
    country = body.get("country") or "all"
    if country == "all":
        targets = list(COUNTRIES)
    else:
        _require_country(country)
        targets = [country]
    await simulator_client.set_mode(mode, targets)
    return await simulation_status()


@app.post("/api/simulation/test-alert", dependencies=[SIMULATION])
async def simulation_test_alert(request: Request):
    """Déclenche UN type d'alerte précis sur un entrepôt : {"type": ..., "warehouseId": ...}.

    - temperature_high|low, humidity_high|low : le simulateur publie une mesure
      hors seuil en MQTT (chemin réel : backend pays → alerte → email).
    - lot_age : le backend pays crée un lot de test périmé (alerte immédiate).
    `alreadyActive` = une alerte de cette cause est déjà active sur l'entrepôt :
    l'anti-doublon ne créera alors ni nouvelle alerte ni email.
    """
    body = await request.json()
    kind = body.get("type")
    warehouse_id = body.get("warehouseId") or ""
    alert_type = simulator_client.TEST_ALERTS.get(kind)
    if alert_type is None:
        raise HTTPException(
            status_code=400,
            detail=f"Type invalide (attendu : {', '.join(simulator_client.TEST_ALERTS)})")
    country = cc.country_from_id(warehouse_id)
    if country is None:
        raise HTTPException(status_code=400, detail=f"Entrepôt inconnu : {warehouse_id}")

    result = {"type": kind, "alertType": alert_type, "warehouseId": warehouse_id,
              "country": country, "alreadyActive": False}
    if alert_type == "lot_age":
        status, lot = await cc.call(country, "POST", "/simulation/expired-lot",
                                    json={"warehouseId": warehouse_id})
        _raise_for_country_error(status, lot)
        result["lotId"] = lot.get("id")
        return result

    active = await cc.get(country, "/alerts",
                          params={"type": alert_type, "status": "active"}) or []
    result["alreadyActive"] = any(a.get("warehouseId") == warehouse_id for a in active)
    result["reading"] = await simulator_client.inject(warehouse_id, kind)
    return result
