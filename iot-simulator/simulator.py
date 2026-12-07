"""Simulateur de capteurs ESP32 + DHT22.

Publie température/humidité en MQTT pour les entrepôts des 3 pays.
Topic   : futurekawa/<pays>/<warehouseId>/measurement
Payload : {"warehouseId": "...", "temperature": 28.4, "humidity": 54.1}

Le mode est réglable PAR PAYS, à chaud, via une petite API HTTP interne
(appelée par le backend central, jamais exposée hors du réseau Docker) :
  GET  /status                       -> modes + dernières mesures par pays
  POST /mode {"mode": "...", "countries": ["brazil", ...]}
  POST /inject {"warehouseId": "w-br-1", "kind": "temperature_high"}
Modes : normal (dans les seuils) | anomalies (dépassements → alertes) | pause.
Injection : publie UNE mesure ciblée pour tester un type d'alerte précis
(temperature_high | temperature_low | humidity_high | humidity_low).

Variables d'environnement :
  MQTT_HOST, MQTT_PORT
  SIM_MODE          = mode initial de tous les pays (défaut normal)
  SIM_INTERVAL      = secondes entre deux cycles (défaut 10)
  SIM_ANOMALY_RATE  = probabilité d'anomalie par mesure en mode anomalies (0.35)
  SIM_HTTP_PORT     = port de l'API interne (défaut 8000)
  INTERNAL_API_TOKEN = si défini, exigé dans l'en-tête X-Internal-Token
"""
import json
import os
import random
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import paho.mqtt.client as mqtt

MQTT_HOST = os.getenv("MQTT_HOST", "localhost")
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
SIM_INTERVAL = float(os.getenv("SIM_INTERVAL", "10"))
ANOMALY_RATE = float(os.getenv("SIM_ANOMALY_RATE", "0.35"))
HTTP_PORT = int(os.getenv("SIM_HTTP_PORT", "8000"))
INTERNAL_API_TOKEN = os.getenv("INTERNAL_API_TOKEN", "")

MODES = ("normal", "anomalies", "pause")
INJECT_KINDS = ("temperature_high", "temperature_low", "humidity_high", "humidity_low")

# (pays, warehouseId, ideal_temp, ideal_humidity)
WAREHOUSES = [
    ("brazil", "w-br-1", 29, 55),
    ("brazil", "w-br-2", 29, 55),
    ("ecuador", "w-ec-1", 31, 60),
    ("ecuador", "w-ec-2", 31, 60),
    ("colombia", "w-co-1", 26, 80),
    ("colombia", "w-co-2", 26, 80),
]
COUNTRIES = sorted({w[0] for w in WAREHOUSES})

TOL_TEMP = 3
TOL_HUM = 2

_initial_mode = os.getenv("SIM_MODE", "normal").lower()
if _initial_mode not in MODES:
    _initial_mode = "normal"

# État partagé entre la boucle de publication et l'API HTTP.
_lock = threading.Lock()
_modes = {c: _initial_mode for c in COUNTRIES}
_last = {}  # warehouseId -> dernière mesure publiée
_mqtt = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)


def _reading(ideal_temp, ideal_hum, anomaly: bool):
    if anomaly:
        # Pousse au-delà de la tolérance pour déclencher une alerte.
        temp = ideal_temp + random.choice([-1, 1]) * random.uniform(TOL_TEMP + 1, TOL_TEMP + 4)
        hum = ideal_hum + random.choice([-1, 1]) * random.uniform(TOL_HUM + 1, TOL_HUM + 3)
    else:
        temp = ideal_temp + random.uniform(-(TOL_TEMP - 1), TOL_TEMP - 1)
        hum = ideal_hum + random.uniform(-(TOL_HUM - 0.5), TOL_HUM - 0.5)
    return round(temp, 1), round(max(0, min(100, hum)), 1)


def _publish(country, wid, temp, hum, anomaly):
    payload = json.dumps({"warehouseId": wid, "temperature": temp, "humidity": hum})
    topic = f"futurekawa/{country}/{wid}/measurement"
    _mqtt.publish(topic, payload)
    reading = {"warehouseId": wid, "temperature": temp, "humidity": hum,
               "anomaly": anomaly, "at": datetime.now(timezone.utc).isoformat()}
    with _lock:
        _last[wid] = reading
    flag = " ⚠ ANOMALIE" if anomaly else ""
    print(f"[SIM] {topic} -> {temp}°C / {hum}%{flag}", flush=True)
    return reading


def inject(wid: str, kind: str) -> dict:
    """Publie une mesure qui ne dépasse QUE le seuil demandé (l'autre valeur est idéale)."""
    country, _, it, ih = next(w for w in WAREHOUSES if w[1] == wid)
    temp, hum = float(it), float(ih)
    if kind == "temperature_high":
        temp = it + TOL_TEMP + 2
    elif kind == "temperature_low":
        temp = it - TOL_TEMP - 2
    elif kind == "humidity_high":
        hum = ih + TOL_HUM + 2
    elif kind == "humidity_low":
        hum = ih - TOL_HUM - 2
    print(f"[SIM] Test d'alerte demandé : {kind} sur {wid}", flush=True)
    return _publish(country, wid, round(temp, 1), round(max(0, min(100, hum)), 1), True)


def status() -> dict:
    with _lock:
        return {
            "interval": SIM_INTERVAL,
            "modes": list(MODES),
            "countries": {
                c: {
                    "mode": _modes[c],
                    "warehouses": [_last[w[1]] for w in WAREHOUSES
                                   if w[0] == c and w[1] in _last],
                }
                for c in COUNTRIES
            },
        }


def set_mode(mode: str, countries) -> None:
    with _lock:
        for c in countries:
            if c in _modes:
                _modes[c] = mode
    print(f"[SIM] Mode '{mode}' appliqué à : {', '.join(countries)}", flush=True)


class _Handler(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        if INTERNAL_API_TOKEN and self.headers.get("X-Internal-Token") != INTERNAL_API_TOKEN:
            self._send(403, {"detail": "Jeton interne invalide"})
            return False
        return True

    def do_GET(self):  # noqa: N802
        if self.path == "/health":
            return self._send(200, {"status": "ok"})
        if not self._authorized():
            return None
        if self.path == "/status":
            return self._send(200, status())
        return self._send(404, {"detail": "Introuvable"})

    def do_POST(self):  # noqa: N802
        if not self._authorized():
            return None
        if self.path not in ("/mode", "/inject"):
            return self._send(404, {"detail": "Introuvable"})
        try:
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, json.JSONDecodeError):
            return self._send(400, {"detail": "JSON invalide"})
        if self.path == "/inject":
            wid, kind = body.get("warehouseId"), body.get("kind")
            if wid not in {w[1] for w in WAREHOUSES}:
                return self._send(400, {"detail": f"Entrepôt inconnu : {wid}"})
            if kind not in INJECT_KINDS:
                return self._send(400, {"detail": f"Type de test inconnu : {kind}"})
            return self._send(200, inject(wid, kind))
        mode = body.get("mode")
        countries = body.get("countries") or COUNTRIES
        if mode not in MODES:
            return self._send(400, {"detail": f"Mode invalide : {mode}"})
        unknown = [c for c in countries if c not in COUNTRIES]
        if unknown:
            return self._send(400, {"detail": f"Pays inconnus : {unknown}"})
        set_mode(mode, countries)
        return self._send(200, status())

    def log_message(self, *args):  # silence des logs d'accès HTTP
        pass


def _start_http():
    server = ThreadingHTTPServer(("0.0.0.0", HTTP_PORT), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True, name="sim-http").start()
    print(f"[SIM] API de pilotage sur le port {HTTP_PORT}", flush=True)


def main():
    while True:
        try:
            _mqtt.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
            break
        except Exception as exc:  # noqa: BLE001
            print(f"[SIM] Broker indisponible ({exc}), nouvel essai dans 5s", flush=True)
            time.sleep(5)
    _mqtt.loop_start()
    _start_http()
    print(f"[SIM] Démarré — mode initial={_initial_mode}, intervalle={SIM_INTERVAL}s",
          flush=True)

    while True:
        for country, wid, it, ih in WAREHOUSES:
            with _lock:
                mode = _modes[country]
            if mode == "pause":
                continue
            anomaly = mode == "anomalies" and random.random() < ANOMALY_RATE
            temp, hum = _reading(it, ih, anomaly)
            _publish(country, wid, temp, hum, anomaly)
        time.sleep(SIM_INTERVAL)


if __name__ == "__main__":
    main()
