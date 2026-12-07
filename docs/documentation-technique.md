# FutureKawa — Documentation technique

Ce document décrit toute l'application : son but, son architecture, la logique métier, les outils utilisés, la sécurité, les tests et la chaîne CI/CD.

---

## 1. Le projet en bref

FutureKawa suit les stocks de **café vert** stockés dans des entrepôts au **Brésil**, en **Équateur** et en **Colombie**. L'application surveille aussi les conditions de stockage.

Ce qu'elle fait :
- elle reçoit en continu la **température** et l'**humidité** mesurées par des capteurs IoT dans chaque entrepôt ;
- elle déclenche des **alertes** quand les conditions sortent des seuils, ou quand un lot est stocké depuis trop longtemps ;
- elle prévient les responsables **par email**, sans les inonder de doublons ;
- elle aide à prioriser les expéditions avec la méthode **FIFO** (premier entré, premier sorti) ;
- elle offre une interface web avec trois rôles : administrateur, gestionnaire et utilisateur.

---

## 2. Architecture générale

```
 Capteurs IoT (ESP32 + DHT22)          Simulateur IoT (Python)
            │  MQTT                             │  MQTT
            └───────────────┬───────────────────┘
                            ▼
                 Broker MQTT (Mosquitto)
         topic : futurekawa/<pays>/<entrepôt>/measurement
            │                 │                 │                │
            ▼                 ▼                 ▼                ▼
   Backend Brésil    Backend Équateur   Backend Colombie      Node-RED
   (FastAPI)         (FastAPI)          (FastAPI)             (alerting email)
       │                 │                  │
   BDD Brésil        BDD Équateur       BDD Colombie       (PostgreSQL : 1 base par pays)
            ▲                 ▲                 ▲
            └──── HTTP (jeton interne) ─────────┘
                            │
                 Backend Central (FastAPI) ── BDD Central (utilisateurs)
                            ▲
                            │  HTTP /api (jeton JWT)
                 Frontend React (Nginx en prod / Vite en dev)
                            ▲
                       Navigateur
```

### Les services (docker-compose)

| Service | Technologie | Port exposé | Rôle |
|---|---|---|---|
| `postgres` | PostgreSQL 16 | 5432 | 4 bases : `futurekawa_brazil`, `futurekawa_ecuador`, `futurekawa_colombia`, `futurekawa_central` |
| `mosquitto` | Eclipse Mosquitto 2 | 1883 | Broker MQTT qui reçoit les mesures des capteurs |
| `backend-brazil` / `-ecuador` / `-colombia` | Python, FastAPI | 8011 / 8012 / 8013 | Backend Pays : une seule image lancée 3 fois avec `COUNTRY` différent |
| `central` | Python, FastAPI | 8001 | Backend Central : authentification, droits, consolidation |
| `iot-simulator` | Python, paho-mqtt | interne | Simule les capteurs de tous les entrepôts |
| `node-red` | Node-RED | 1880 | Flux d'alerting par email, indépendant des backends |
| `frontend` | React + Nginx | 8082 | Interface web |

Tout se lance avec une seule commande : `docker compose up -d --build`.

---

## 3. Base de données

### Modèle conceptuel (MCD)

Entités : **Pays**, **Exploitation**, **Entrepôt**, **Lot**, **Mesure**, **Alerte**.

- Un pays possède plusieurs exploitations et plusieurs entrepôts.
- Un entrepôt stocke plusieurs lots et reçoit plusieurs mesures.
- Une alerte concerne toujours un entrepôt, et parfois un lot précis (alerte d'âge).

### Implémentation physique

Il y a **une base PostgreSQL par pays** : les données d'un pays restent dans sa base. C'est le choix d'une architecture distribuée, chaque pays étant autonome.

| Table (base pays) | Contenu |
|---|---|
| `warehouses` | id, nom, pays, localisation, exploitation, température et humidité courantes |
| `lots` | id, entrepôt, exploitation, date de stockage, statut (`conforme`, `alerte`, `perime`, `expedie`), poids, variété, grade |
| `measurements` | entrepôt, température, humidité, horodatage |
| `alerts` | type (`temperature`, `humidity`, `lot_age`), gravité, entrepôt, lot éventuel, message, statut (`active`, `resolved`), clé anti-doublon |
| `alert_notifications` | historique des emails : alerte, destinataire, statut (`pending`, `sent`, `failed`, `skipped`), date, erreur |

| Table (base centrale) | Contenu |
|---|---|
| `users` | email, nom, mot de passe **haché** (bcrypt), rôle, pays de rattachement, actif ou non |

Au niveau physique, le pays n'est pas une table (il correspond à une base) et l'exploitation est un champ texte. Le MCD les représente comme entités, car ce sont des concepts métier.

---

## 4. Le Backend Pays

C'est **une seule application FastAPI** lancée trois fois. La variable d'environnement `COUNTRY` (`brazil`, `ecuador` ou `colombia`) détermine la base utilisée et les seuils du pays.

### Seuils par pays

| Pays | Température idéale | Humidité idéale | Plage acceptée |
|---|---|---|---|
| Brésil | 29 °C | 55 % | 26 à 32 °C, 53 à 57 % |
| Équateur | 31 °C | 60 % | 28 à 34 °C, 58 à 62 % |
| Colombie | 26 °C | 80 % | 23 à 29 °C, 78 à 82 % |

La tolérance est de ±3 °C et ±2 %. Les bornes sont incluses : une mesure exactement égale à la borne est conforme.

### Réception des mesures

1. Le backend s'abonne au topic MQTT de son pays, `futurekawa/<pays>/+/measurement`.
2. Pour chaque mesure, il l'enregistre, met à jour les valeurs courantes de l'entrepôt, puis l'évalue.

### Règles d'alerte

- **Température ou humidité hors plage** → alerte sur l'entrepôt. La gravité dépend du dépassement : `low` en dessous de 0,5, `medium` à partir de 0,5, `high` à partir de 1,5, `critical` à partir de 3.
- **Statut des lots** :
  - quand l'entrepôt est hors plage, ses lots passent en `alerte` ;
  - quand il revient dans la plage, ils redeviennent `conforme` ;
  - un lot `perime` ou `expedie` ne change plus.
- **Âge des lots**, vérifié toutes les heures par une tâche de fond, ainsi qu'à l'initialisation des données :
  - à partir de 330 jours : alerte `high`, « proche de la limite » ;
  - au-delà de 365 jours : le lot passe `perime`, avec une alerte `critical`.

### Méthode FIFO

La route `/fifo` renvoie les lots non expédiés, triés du plus ancien au plus récent. On sait ainsi quels lots expédier en priorité.

### Indicateurs (KPI)

Par pays, l'application calcule :
- le nombre total de lots ;
- le nombre de lots conformes ;
- le **taux de conformité**, en pourcentage de lots `conforme` ;
- le nombre d'alertes actives.

### Emails et anti-doublon

Les alertes partent par email vers le responsable du pays, en SMTP (Gmail). Trois protections évitent les doublons :

1. **Une seule alerte active par cause.** La cause est identifiée par une clé, par exemple `temperature:w-br-1`. Un index unique partiel en base garantit la règle, même si deux traitements arrivent en même temps. Les mesures suivantes ne recréent pas d'alerte tant qu'elle n'est pas résolue.
2. **Un seul email par alerte et par destinataire.** Une contrainte unique sur `(alerte, destinataire)` dans `alert_notifications` le garantit.
3. **Délai de 6 h par cause.** Si la même cause est déjà partie par email au même destinataire il y a moins de 6 h, même après une résolution, la nouvelle alerte est créée mais l'email est marqué `skipped`. Le délai se règle avec `ALERT_EMAIL_COOLDOWN_HOURS`.

Sans configuration SMTP, l'email s'affiche dans la console (mode démo). En cas d'échec SMTP, l'erreur est enregistrée et le backend ne réessaie pas en boucle.

### Sécurité inter-services

Les routes du Backend Pays exigent un **jeton interne** (`X-Internal-Token`). Seul le Backend Central le connaît, donc un client extérieur ne peut pas appeler un backend pays directement.

---

## 5. Le Backend Central

Il ne stocke **aucune donnée métier**. Sa base ne contient que les comptes utilisateurs.

Pour chaque requête, il :
1. vérifie l'identité de l'utilisateur (jeton JWT) ;
2. vérifie ses **droits** : rôle et pays ;
3. appelle le bon Backend Pays, ou les trois en parallèle (« fan-out », avec `httpx` en asynchrone) ;
4. **consolide** les réponses, par exemple pour le tableau de bord global ;
5. renvoie le résultat au frontend.

Si un pays ne répond pas, les autres pays restent affichés : la panne d'un backend pays ne bloque pas toute l'application.

### Principales routes

| Méthode | Route | Rôle |
|---|---|---|
| POST | `/api/auth/login` | Connexion, renvoie un jeton |
| GET | `/api/auth/me` | Profil et permissions |
| GET | `/api/dashboard` | Tableau de bord consolidé |
| GET | `/api/lots` | Tous les lots visibles |
| POST | `/api/lots` | Créer un lot |
| PATCH | `/api/lots/{id}/status` | Changer le statut d'un lot |
| DELETE | `/api/lots/{id}` | Supprimer un lot |
| GET | `/api/countries/{pays}/fifo` | Lots triés FIFO |
| GET | `/api/countries/{pays}/kpis` | Indicateurs du pays |
| GET | `/api/sensors/current` | Dernières mesures |
| GET | `/api/alerts` | Alertes, filtrables par pays et par type |
| POST | `/api/alerts/{id}/resolve` | Résoudre une alerte |
| GET | `/api/alerts/{id}/notifications` | Historique des emails d'une alerte |
| `*` | `/api/users…` | Gestion des comptes (admin) |
| GET, POST | `/api/simulation`, `/api/simulation/test-alert` | Pilotage du simulateur (admin) |

---

## 6. Sécurité et gestion des utilisateurs

### Authentification

- Les mots de passe sont **hachés avec bcrypt**, jamais stockés en clair. Ils doivent faire au moins 8 caractères, avec au moins une lettre et un chiffre.
- À la connexion, l'utilisateur reçoit un **jeton JWT** signé (HS256) valable **8 heures**. Le frontend l'envoie ensuite dans l'en-tête `Authorization: Bearer …`.
- **Anti force brute** : après 5 échecs, la connexion est bloquée 15 minutes.
- Le message d'erreur est le même pour un email inconnu et pour un mauvais mot de passe. On ne révèle donc pas quels comptes existent.
- Désactiver un compte ou changer son rôle prend effet **immédiatement** : les jetons existants sont invalidés.

### Rôles et droits

| Rôle | Ce qu'il voit | Ce qu'il peut modifier |
|---|---|---|
| **Administrateur** | tous les pays | tous les pays, les utilisateurs, le registre des pays, la simulation |
| **Gestionnaire** | uniquement son pays | lots, entrepôts et alertes de son pays |
| **Utilisateur** | son pays s'il y est rattaché, sinon tous (siège) | rien : lecture seule |

Les droits sont **vérifiés côté serveur** à chaque requête. L'interface masque aussi les boutons non autorisés, mais c'est le serveur qui décide.

Garde-fous : un admin ne peut pas se rétrograder, se désactiver ou se supprimer, et il reste toujours au moins un admin actif.

Au premier démarrage, un compte admin est créé à partir de `ADMIN_EMAIL` et `ADMIN_PASSWORD`. Si le mot de passe est vide, il est généré aléatoirement et affiché dans les logs.

---

## 7. IoT : capteurs, simulateur et Node-RED

### Capteurs réels (prototype)

Le dossier `ESP32/` contient un montage **Wokwi** : un ESP32 DevKit avec un capteur **DHT22** (température et humidité), sous **MicroPython**. Le capteur publie ses mesures en MQTT sur le même topic que le simulateur.

### Simulateur IoT

Un script Python publie une mesure pour chaque entrepôt toutes les 10 secondes. Trois modes sont réglables par pays :
- `normal` : valeurs dans les seuils (mode par défaut) ;
- `anomalies` : dépassements aléatoires ;
- `pause` : aucune mesure envoyée.

L'administrateur le pilote depuis la page **Simulation IoT**. Il peut aussi y tester chaque type d'alerte :
- température trop haute ou trop basse ;
- humidité trop haute ou trop basse ;
- lot périmé.

### Node-RED

Node-RED propose un second circuit d'alerting, visuel et indépendant des backends :

```
MQTT in (capteurs) → Détection seuils → Anti-doublon email (délai 6 h) → Email (ou log console)
```

Ce flux montre qu'on peut ajouter de l'alerting sans toucher au code des backends.

---

## 8. Le Frontend

- **React 19** pour les pages, **React Router 7** pour la navigation, **Tailwind CSS 3** pour le style, **Vite 8** pour le build et le serveur de développement.
- Pages :
  - Connexion ;
  - Tableau de bord ;
  - Pays : entrepôts, mesures et lots ;
  - Détail d'un lot ;
  - Alertes ;
  - Profil ;
  - Utilisateurs (admin) ;
  - Simulation IoT (admin).
- Le frontend ne parle **qu'au Backend Central**, via `/api` :
  - en développement, le proxy Vite redirige `/api` vers `localhost:8001` ;
  - en production, **Nginx** sert les fichiers compilés et redirige `/api` vers le conteneur `central`.
- Le code n'a pas à changer entre développement et production.

---

## 9. Outils utilisés

| Domaine | Outil | Pourquoi |
|---|---|---|
| Langage backend | Python 3.12 | Simple, riche en bibliothèques |
| Framework API | FastAPI (+ Uvicorn) | Rapide, validation automatique (Pydantic), documentation Swagger auto (`/docs`) |
| ORM | SQLAlchemy 2 | Accès base indépendant du SGBD (PostgreSQL en prod, SQLite en test) |
| Base de données | PostgreSQL 16 | Fiable, index partiels (anti-doublon) |
| Messagerie IoT | MQTT (Mosquitto, paho-mqtt) | Protocole léger, standard de l'IoT, modèle publication / abonnement |
| Appels inter-services | httpx (asynchrone) | Interroger les 3 pays en parallèle |
| Sécurité | bcrypt, PyJWT | Hachage des mots de passe, jetons signés |
| Alerting visuel | Node-RED | Flux low-code, nœud email |
| Frontend | React, React Router, Tailwind, Vite | Interface moderne, build rapide |
| Serveur web | Nginx | Sert le frontend et sert de proxy `/api` en production |
| Conteneurs | Docker, Docker Compose | Tout l'environnement en une commande, identique partout |
| Tests | pytest, FastAPI TestClient | Tests unitaires et tests d'API |
| Qualité | Ruff (Python), ESLint (JS) | Analyse statique du code |
| CI | Jenkins (pipeline déclarative, `Jenkinsfile`) | Automatisation des tests à chaque build |
| Prototype IoT | ESP32, DHT22, MicroPython, Wokwi | Simulation d'un vrai capteur |
| Versionnement | Git, GitHub (branches, pull requests) | Travail en équipe |

---

## 10. Tests

### Stratégie

- Les tests tournent sur une base **SQLite en mémoire**. Ils sont rapides et isolés, et un garde-fou empêche de toucher à PostgreSQL.
- Les emails sont **interceptés** : on vérifie qui aurait reçu quoi, sans rien envoyer réellement.
- Le Backend Central est testé avec des **faux backends pays et un faux simulateur**, pour tester la logique du central seule.
- Chaque test produit un rapport **JUnit XML** (`reports/junit.xml`), que Jenkins lit.

### Couverture fonctionnelle

**Backend Pays (44 tests)**

| Fichier | Ce qui est vérifié |
|---|---|
| `test_alerts.py` | Mesure hors seuil (température, humidité) qui crée une alerte ; bornes incluses ; lot de plus de 365 jours périmé ; anti-doublon ; nouvelle alerte possible après résolution |
| `test_fifo.py` | Tri du plus ancien au plus récent ; lots expédiés exclus ; limite respectée |
| `test_api.py` | Routes CRUD des lots, mesures, alertes, compteurs, filtres, erreurs 400 et 404, simulation d'un lot périmé |
| `test_email_dedup.py` | Un seul email par alerte et par destinataire ; destinataires fusionnés ; échec SMTP tracé ; délai de 6 h (avant, après, autre cause, désactivé) ; concurrence (index unique) ; jeton interne exigé |

**Backend Central (123 tests, en comptant les tests paramétrés)**

| Fichier | Ce qui est vérifié |
|---|---|
| `test_auth.py` | Connexion OK ou refusée ; même message d'erreur ; compte désactivé ; verrouillage après échecs ; jeton absent ou invalide ; changement de mot de passe et règles de robustesse ; création de l'admin initial |
| `test_permissions.py` | Session obligatoire ; lecture pour tous ; utilisateur en lecture seule ; gestionnaire limité à son pays ; admin partout ; jeton interne transmis aux pays |
| `test_users.py` | Gestion des comptes par l'admin ; email en double (409) ; changement de rôle immédiat ; désactivation qui coupe les sessions ; « il reste toujours un admin » |
| `test_country_visibility.py` | Un gestionnaire ne voit que son pays ; l'admin voit tout ; simulation réservée à l'admin ; tests d'alerte |

**Frontend** : ESLint et un build de production (`npm run build`) vérifient que le code compile.

### Lancer les tests à la main

```bash
cd backend/backend-country     # ou backend/backend-central
python -m venv .venv
.venv\Scripts\activate         # Windows
pip install -r requirements.txt -r requirements-dev.txt
pytest                         # tests
ruff check .                   # qualité
```

---

## 11. CI/CD

### C'est quoi ?

- **CI (intégration continue)** : à chaque modification du code, une machine récupère le code, installe les dépendances, lance **automatiquement** les tests et l'analyse qualité. Un test cassé rend le build rouge, et l'équipe le voit tout de suite.
- **CD (déploiement / livraison continue)** : si la CI est verte, l'application est construite, empaquetée en images Docker et déployée automatiquement, ou après une validation manuelle.

### Pipeline actuelle (Jenkins, `Jenkinsfile`)

Jenkins tourne sur la machine de développement Windows (http://localhost:8080). Le job est de type « Pipeline script from SCM » : il lit le `Jenkinsfile` à la racine du dépôt Git.

| Étape | Ce qu'elle fait |
|---|---|
| 1. Checkout | Récupère le code depuis Git |
| 2. Setup Python | Crée un environnement virtuel pour chaque backend et installe les dépendances |
| 3. Test | Lance `pytest` sur le Backend Pays puis sur le Backend Central |
| 4. Qualité | Lance `ruff check` sur les deux backends |
| Toujours, à la fin | Publie les rapports JUnit (onglet *Test Result*, graphe de tendance) et les archive comme artefacts |

Options :
- un seul build à la fois (`disableConcurrentBuilds`) ;
- délai maximum de 20 minutes ;
- logs horodatés.

Le build se déclenche avec **Build Now**, ou automatiquement par *Poll SCM* ou par un webhook GitHub.

Toute erreur arrête la pipeline et la marque en rouge, avec l'étape fautive.

### Déploiement actuel

Le déploiement se fait avec Docker Compose (`docker compose up -d --build`). Chaque service a son `Dockerfile`, et les images de production n'embarquent pas les outils de test (`requirements-dev.txt`).

### Plan CI/CD cible (évolutions prévues)

| Étape | Contenu |
|---|---|
| Frontend | `npm ci`, `npm run lint`, `npm run build` dans la pipeline |
| Build | `docker compose build` de toutes les images |
| Package | Tag des images `<service>:<numéro de build>` et `latest`, puis envoi vers un registre (Docker Hub ou GitHub Container Registry) |
| Déploiement de recette | Déploiement automatique sur un environnement de test, puis smoke test (`/api/health`, connexion) |
| Production | Déploiement après **validation manuelle** (`input` Jenkins), avec possibilité de revenir à l'image précédente |
| Sécurité | Analyse des dépendances et des images (ex. `pip-audit`, Trivy), secrets stockés dans les *Credentials* Jenkins |

---

## 12. Configuration (`.env`)

Les secrets ne sont **jamais commités** : le `.env` est ignoré par Git, et `.env.example` documente les variables.

| Variable | Rôle |
|---|---|
| `JWT_SECRET` | Clé de signature des jetons |
| `ADMIN_EMAIL`, `ADMIN_PASSWORD` | Compte admin initial |
| `INTERNAL_API_TOKEN` | Jeton partagé entre le central et les pays |
| `SMTP_*` | Serveur email (Gmail : mot de passe d'application) |
| `ALERT_MANAGER_EMAIL`, `ALERT_EXTRA_RECIPIENTS`, `SMTP_TO` | Destinataires des alertes |
| `ALERT_EMAIL_COOLDOWN_HOURS` | Délai anti-doublon (6 h par défaut) |
| `SIM_MODE` | Mode initial du simulateur (`normal` par défaut) |
