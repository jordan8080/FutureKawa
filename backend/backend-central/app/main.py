"""Backend CENTRAL (siège). Consolide les 3 backends pays + gère les utilisateurs.

Le frontend parle UNIQUEMENT à ce service. Toutes les routes sont préfixées /api.
Sa base ne contient que les comptes utilisateurs ; les données métier restent
dans les bases pays. Chaque route vérifie l'authentification et les permissions
du rôle (cf. permissions.py) AVANT de relayer la requête vers un pays.
"""
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import config
from . import country_client as cc
from .config import CORS_ORIGINS, COUNTRIES
from .database import SessionLocal, ensure_database, init_db
from .models import User
from .permissions import ensure_country_scope, require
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
READ = Depends(require("data:read"))
LOTS_WRITE = require("lots:write")
WAREHOUSES_WRITE = require("warehouses:write")
ALERTS_RESOLVE = require("alerts:resolve")
COUNTRIES_MANAGE = Depends(require("countries:manage"))


def _require_country(country: str):
    if country not in COUNTRIES:
        raise HTTPException(status_code=404, detail=f"Pays inconnu: {country}")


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


@app.get("/api/countries", dependencies=[READ])
async def list_countries():
    return [{k: v for k, v in c.items() if k != "url"} for c in COUNTRIES.values()]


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
@app.get("/api/lots", dependencies=[READ])
async def all_lots():
    lots = await cc.fan_out_concat("/lots")
    return sorted(lots, key=lambda lot: lot.get("storedAt") or "")  # FIFO global


@app.get("/api/countries/{country}/lots", dependencies=[READ])
async def country_lots(country: str):
    _require_country(country)
    return await cc.get(country, "/lots")


@app.get("/api/warehouses/{warehouse_id}/lots", dependencies=[READ])
async def warehouse_lots(warehouse_id: str):
    return await _route_by_id(warehouse_id, "GET", f"/warehouses/{warehouse_id}/lots")


@app.get("/api/lots/{lot_id}", dependencies=[READ])
async def lot_detail(lot_id: str):
    country = cc.country_from_id(lot_id)
    if country is None:
        return None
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
@app.get("/api/warehouses/{warehouse_id}/sensors", dependencies=[READ])
async def warehouse_sensors(warehouse_id: str, limit: int | None = None):
    country = cc.country_from_id(warehouse_id)
    if country is None:
        return []
    params = {"limit": limit} if limit else None
    return await cc.get(country, f"/warehouses/{warehouse_id}/sensors", params=params)


@app.get("/api/countries/{country}/sensors/latest", dependencies=[READ])
async def country_sensors_latest(country: str):
    _require_country(country)
    return await cc.get(country, "/sensors/latest")


@app.get("/api/sensors/current", dependencies=[READ])
async def sensors_current():
    return await cc.fan_out_concat("/sensors/current")


# ─── Entrepôts ────────────────────────────────────────────────────────────────
@app.get("/api/warehouses", dependencies=[READ])
async def all_warehouses():
    return await cc.fan_out_concat("/warehouses")


@app.get("/api/countries/{country}/warehouses", dependencies=[READ])
async def country_warehouses(country: str):
    _require_country(country)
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


@app.get("/api/warehouses/{warehouse_id}", dependencies=[READ])
async def warehouse_detail(warehouse_id: str):
    country = cc.country_from_id(warehouse_id)
    if country is None:
        return None
    return await cc.get(country, f"/warehouses/{warehouse_id}")


@app.delete("/api/warehouses/{warehouse_id}")
async def delete_warehouse(warehouse_id: str, user: User = Depends(WAREHOUSES_WRITE)):
    _scope_by_id(user, "warehouses:write", warehouse_id)
    return await _route_by_id(warehouse_id, "DELETE", f"/warehouses/{warehouse_id}")


# ─── Alertes ──────────────────────────────────────────────────────────────────
@app.get("/api/alerts", dependencies=[READ])
async def all_alerts(country: str | None = None, type: str | None = None,
                     status: str | None = None):
    params = {k: v for k, v in {"type": type, "status": status}.items() if v}
    if country and country != "all":
        _require_country(country)
        alerts = await cc.get(country, "/alerts", params=params) or []
    else:
        alerts = await cc.fan_out_concat("/alerts", params=params)
    return sorted(alerts, key=lambda a: a.get("createdAt") or "", reverse=True)


@app.get("/api/alerts/count", dependencies=[READ])
async def alerts_count():
    active = total = 0
    for data in await cc.fan_out("GET", "/alerts/count"):
        active += (data or {}).get("active", 0)
        total += (data or {}).get("total", 0)
    return {"active": active, "total": total}


@app.post("/api/alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: str, user: User = Depends(ALERTS_RESOLVE)):
    _scope_by_id(user, "alerts:resolve", alert_id)
    return await _route_by_id(alert_id, "POST", f"/alerts/{alert_id}/resolve")


@app.get("/api/alerts/{alert_id}/notifications", dependencies=[READ])
async def alert_notifications(alert_id: str):
    """Historique des envois d'email (anti-duplication : un envoi par destinataire)."""
    return await _route_by_id(alert_id, "GET", f"/alerts/{alert_id}/notifications")


# ─── Consolidation / KPIs ─────────────────────────────────────────────────────
@app.get("/api/dashboard", dependencies=[READ])
async def dashboard():
    per_country = []
    totals = {"totalLots": 0, "conformeLots": 0, "perimeLots": 0, "activeAlerts": 0}
    for data in await cc.fan_out("GET", "/kpis"):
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


@app.get("/api/countries/{country}/kpis", dependencies=[READ])
async def country_kpis(country: str):
    _require_country(country)
    return await cc.get(country, "/kpis")


@app.get("/api/countries/{country}/fifo", dependencies=[READ])
async def country_fifo(country: str, limit: int = 10):
    _require_country(country)
    return await cc.get(country, "/fifo", params={"limit": limit})
