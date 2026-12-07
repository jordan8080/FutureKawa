"""Client HTTP vers le simulateur IoT (API interne, non exposée hors Docker)."""
import httpx
from fastapi import HTTPException

from . import config

MODES = ("normal", "anomalies", "pause")

# Tests d'alerte : type demandé -> (type d'alerte créé, sens du dépassement).
# lot_age n'est pas une mesure : il est traité par le backend pays.
TEST_ALERTS = {
    "temperature_high": "temperature",
    "temperature_low": "temperature",
    "humidity_high": "humidity",
    "humidity_low": "humidity",
    "lot_age": "lot_age",
}

_client = httpx.AsyncClient(timeout=5.0)


def _headers():
    token = config.INTERNAL_API_TOKEN
    return {"X-Internal-Token": token} if token else {}


async def close_client():
    await _client.aclose()


async def _request(method: str, path: str, json=None) -> dict:
    try:
        resp = await _client.request(method, f"{config.SIMULATOR_URL}{path}", json=json,
                                     headers=_headers())
    except httpx.HTTPError as exc:
        raise HTTPException(status_code=503,
                            detail="Simulateur IoT injoignable") from exc
    if resp.status_code >= 400:
        raise HTTPException(status_code=502,
                            detail=f"Simulateur IoT : erreur {resp.status_code}")
    return resp.json()


async def get_status() -> dict:
    return await _request("GET", "/status")


async def set_mode(mode: str, countries: list[str]) -> dict:
    return await _request("POST", "/mode", json={"mode": mode, "countries": countries})


async def inject(warehouse_id: str, kind: str) -> dict:
    """Publie UNE mesure ciblée (ex. temperature_high) pour tester un type d'alerte."""
    return await _request("POST", "/inject", json={"warehouseId": warehouse_id, "kind": kind})
