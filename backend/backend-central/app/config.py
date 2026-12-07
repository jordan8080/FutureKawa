"""Registre des backends pays interrogés par le central + configuration sécurité."""
import os

COUNTRIES = {
    "brazil": {
        "id": "brazil", "name": "Brésil", "code": "BR", "emoji": "🇧🇷",
        "url": os.getenv("BRAZIL_URL", "http://backend-brazil:8000"),
    },
    "ecuador": {
        "id": "ecuador", "name": "Équateur", "code": "EC", "emoji": "🇪🇨",
        "url": os.getenv("ECUADOR_URL", "http://backend-ecuador:8000"),
    },
    "colombia": {
        "id": "colombia", "name": "Colombie", "code": "CO", "emoji": "🇨🇴",
        "url": os.getenv("COLOMBIA_URL", "http://backend-colombia:8000"),
    },
}

def code_to_country():
    """Map dynamique code (BR/EC/CO) -> id pays (recalculée car le registre évolue)."""
    return {c["code"].upper(): c["id"] for c in COUNTRIES.values()}


def add_country(country: dict):
    COUNTRIES[country["id"]] = country


def remove_country(country_id: str):
    return COUNTRIES.pop(country_id, None)

# Origine autorisée pour CORS (utile si le front attaque le central en direct).
CORS_ORIGINS = os.getenv("CORS_ORIGINS", "*").split(",")

# ─── Utilisateurs / authentification ─────────────────────────────────────────
# Base du central : uniquement les comptes utilisateurs (les données métier
# restent dans les bases pays). Créée automatiquement si absente.
DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql+psycopg2://futurekawa:futurekawa@localhost:5432/futurekawa_central",
)

# Secret de signature des jetons JWT. S'il est vide, un secret aléatoire est
# généré au démarrage (les sessions sont alors perdues à chaque redémarrage).
JWT_SECRET = os.getenv("JWT_SECRET", "")
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))

# Anti force brute : verrouillage temporaire après N échecs de connexion.
LOGIN_MAX_FAILURES = int(os.getenv("LOGIN_MAX_FAILURES", "5"))
LOGIN_LOCK_MINUTES = int(os.getenv("LOGIN_LOCK_MINUTES", "15"))

# Compte administrateur créé au premier démarrage (base utilisateurs vide).
ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@futurekawa.com")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "")
ADMIN_NAME = os.getenv("ADMIN_NAME", "Administrateur")

# Comptes de démonstration (un gestionnaire par pays + un utilisateur).
SEED_DEMO_USERS = os.getenv("SEED_DEMO_USERS", "false").lower() == "true"
DEMO_PASSWORD = os.getenv("DEMO_PASSWORD", "")

# Jeton partagé envoyé aux backends pays (en-tête X-Internal-Token).
INTERNAL_API_TOKEN = os.getenv("INTERNAL_API_TOKEN", "")

# API interne du simulateur IoT (pilotage normal / anomalies / pause).
SIMULATOR_URL = os.getenv("SIMULATOR_URL", "http://iot-simulator:8000").rstrip("/")
