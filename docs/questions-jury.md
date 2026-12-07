# FutureKawa — Questions possibles du jury

Chaque question est suivie d'une réponse courte à donner à l'oral. Les détails sont dans [documentation-technique.md](documentation-technique.md).

---

## 1. Questions générales sur le projet

**Q : Quel problème votre application résout-elle ?**
R : Elle suit les stocks de café vert répartis dans trois pays et surveille la température et l'humidité des entrepôts. Elle alerte les responsables quand les conditions se dégradent ou qu'un lot est trop ancien, pour éviter de perdre de la marchandise.

**Q : Qui sont les utilisateurs ?**
R :
- l'administrateur, au siège : il voit tout et gère les comptes ;
- les gestionnaires de chaque pays : ils gèrent leur pays ;
- les utilisateurs : ils consultent seulement.

**Q : Comment vous êtes-vous répartis le travail ?**
R : À adapter à votre groupe. Exemple : backend (moi), frontend, IoT / Node-RED et CI.

**Q : Quelle a été la plus grande difficulté ?**
R : Éviter les doublons d'alertes et d'emails. Un capteur envoie une mesure toutes les 10 secondes : sans protection, une anomalie produisait un email à chaque mesure. Nous avons ajouté un index unique en base, une contrainte « un email par alerte et par destinataire » et un délai de 6 h.

**Q : Que feriez-vous avec plus de temps ?**
R :
- compléter la CD : déploiement automatique et registre d'images ;
- ajouter des tests frontend ;
- passer en HTTPS ;
- ajouter un tableau de bord historique (graphiques sur plusieurs mois) ;
- envoyer des notifications SMS ;
- ajouter des tests de charge.

---

## 2. Architecture

**Q : Pourquoi séparer un backend par pays et un backend central ?**
R :
- Chaque pays est **autonome** : il garde ses données et continue à recevoir ses mesures même si le siège tombe.
- Les données restent dans leur pays, ce qui peut répondre à des contraintes légales.
- Le central sert de porte d'entrée unique : sécurité et consolidation se font au même endroit.

**Q : Pourquoi une seule application pour les trois pays ?**
R : Pour ne pas dupliquer le code. Une variable d'environnement `COUNTRY` choisit la base et les seuils. Corriger un bug, c'est le corriger pour les trois pays.

**Q : Comment ajouter un quatrième pays ?**
R :
1. ajouter sa configuration (seuils, responsable) ;
2. créer sa base ;
3. lancer une instance de plus dans `docker-compose` ;
4. l'enregistrer dans le registre des pays via l'admin.

Il n'y a aucun nouveau code à écrire.

**Q : Que se passe-t-il si un backend pays tombe ?**
R : Le central interroge les pays en parallèle et gère les erreurs : les pays qui répondent restent affichés. Les mesures restent dans le broker et le backend se reconnecte automatiquement à MQTT et à la base au redémarrage.

**Q : Le Backend Central a-t-il une base de données ?**
R : Oui, mais seulement pour les comptes utilisateurs. Il ne stocke aucune donnée métier : lots, mesures et alertes sont dans les bases pays.

**Q : C'est une architecture microservices ?**
R : Elle en reprend les principes : services séparés, une base par service, communication par HTTP et MQTT, conteneurs indépendants. Mais à notre échelle, on peut plutôt parler d'architecture distribuée par pays.

**Q : Pourquoi le frontend ne parle-t-il pas directement aux backends pays ?**
R : Pour ne pas avoir trois adresses à gérer, ne pas exposer les backends pays et centraliser la vérification des droits. Les backends pays exigent d'ailleurs un jeton interne que seul le central possède.

**Q : Le central n'est-il pas un point unique de défaillance ?**
R : Si, pour l'interface. Mais la collecte des mesures et les alertes continuent dans chaque pays. En production, on pourrait lancer plusieurs instances du central derrière un répartiteur de charge, car il ne garde aucun état en mémoire : le JWT est autonome.

---

## 3. Base de données

**Q : Expliquez votre MCD.**
R : Un pays a des exploitations et des entrepôts. Un entrepôt stocke des lots et reçoit des mesures. Une alerte concerne un entrepôt (température, humidité) ou un lot précis (âge).

**Q : Pourquoi PostgreSQL ?**
R : Il est fiable, open source et transactionnel. Il permet aussi les **index uniques partiels**, que nous utilisons pour garantir une seule alerte active par cause.

**Q : Pourquoi un ORM (SQLAlchemy) ?**
R : Pour écrire les requêtes en Python, éviter les injections SQL (requêtes paramétrées) et changer de base facilement : PostgreSQL en production, SQLite en mémoire pour les tests.

**Q : Comment éviter les injections SQL ?**
R : L'ORM utilise des requêtes paramétrées, et les entrées sont validées par Pydantic avant même d'arriver en base.

**Q : Comment les mesures sont-elles stockées ? Et si la table devient énorme ?**
R : Une ligne par mesure, indexée par entrepôt et par date. Pour de gros volumes, on pourrait purger ou agréger les anciennes mesures, partitionner la table par date, ou utiliser une base de séries temporelles comme TimescaleDB.

**Q : Comment gérez-vous les accès concurrents ?**
R : Si deux mesures hors seuil arrivent en même temps, l'index unique partiel empêche deux alertes actives pour la même cause : la deuxième insertion échoue proprement. Un test le vérifie.

---

## 4. Règles métier

**Q : Comment une alerte est-elle déclenchée ?**
R : Chaque mesure est comparée à la plage du pays (idéal ± 3 °C, ± 2 % d'humidité). Hors plage, une alerte est créée avec une gravité qui dépend du dépassement, et les lots de l'entrepôt passent en statut « alerte ».

**Q : Comment est calculée la gravité ?**
R : D'après l'écart avec la borne :
- moins de 0,5 : faible ;
- à partir de 0,5 : moyenne ;
- à partir de 1,5 : haute ;
- à partir de 3 : critique.

**Q : Une alerte se ferme-t-elle toute seule ?**
R : Non. Elle reste active jusqu'à ce qu'un gestionnaire ou l'administrateur la résolve. C'est voulu : une personne doit constater et traiter le problème. Le statut des lots, lui, redevient « conforme » automatiquement quand les conditions reviennent dans la plage.

**Q : C'est quoi la méthode FIFO et comment l'appliquez-vous ?**
R : « Premier entré, premier sorti ». La route FIFO renvoie les lots non expédiés, du plus ancien au plus récent, pour expédier d'abord les plus anciens et éviter la péremption.

**Q : Quand un lot est-il périmé ?**
R : Au-delà de 365 jours de stockage : il passe « périmé », avec une alerte critique. Dès 330 jours, une alerte « proche de la limite » prévient à l'avance. La vérification tourne toutes les heures.

**Q : Comment calculez-vous le taux de conformité ?**
R : C'est le nombre de lots au statut « conforme » divisé par le nombre total de lots, en pourcentage.

---

## 5. Emails et anti-doublon

**Q : Comment évitez-vous d'envoyer 100 emails pour la même anomalie ?**
R : Avec trois niveaux de protection :
1. une seule alerte active par cause (index unique en base) ;
2. un seul email par alerte et par destinataire (contrainte unique dans l'historique des envois) ;
3. pas de nouvel email pour la même cause dans les 6 h suivantes, même si l'alerte a été résolue puis recréée.

**Q : Pourquoi 6 heures ?**
R : C'est un compromis : on évite le spam si un problème oscille autour du seuil, sans laisser passer un problème qui dure. Le délai est réglable.

**Q : Et si l'envoi de l'email échoue ?**
R : L'échec est enregistré dans l'historique, avec le statut « failed » et le message d'erreur. L'alerte reste visible dans l'interface, donc l'information n'est pas perdue.

**Q : À quoi sert Node-RED si le backend envoie déjà des emails ?**
R : C'est un second circuit d'alerting, visuel et indépendant. Il montre qu'on peut brancher de nouvelles alertes sur le flux MQTT sans modifier les backends. Il a son propre anti-doublon avec un délai de 6 h.

**Q : Où sont stockés les identifiants SMTP ?**
R : Dans le fichier `.env`, qui n'est jamais commité. Pour Gmail, on utilise un **mot de passe d'application**, pas le vrai mot de passe du compte.

---

## 6. IoT et MQTT

**Q : Pourquoi MQTT plutôt que HTTP pour les capteurs ?**
R : MQTT est léger et pensé pour les objets connectés aux ressources et au réseau limités. Il fonctionne en publication / abonnement : le capteur publie sans savoir qui écoute. On peut donc ajouter des abonnés, comme Node-RED, sans toucher aux capteurs.

**Q : Comment sont organisés les topics ?**
R : Sous la forme `futurekawa/<pays>/<entrepôt>/measurement`. Chaque backend pays s'abonne à `futurekawa/<son pays>/+/measurement`, où `+` remplace n'importe quel entrepôt.

**Q : Avez-vous de vrais capteurs ?**
R : Nous avons un prototype ESP32 avec un capteur DHT22, simulé sur Wokwi et programmé en MicroPython. Pour la démonstration, un simulateur Python publie des mesures pour tous les entrepôts. L'administrateur le pilote depuis l'interface : mode normal, anomalies ou pause, et test de chaque type d'alerte.

**Q : Le MQTT est-il sécurisé ?**
R : Dans notre version de démonstration, le broker est dans le réseau Docker interne. En production, on activerait l'authentification par utilisateur et mot de passe, des ACL par topic et le chiffrement TLS (port 8883).

**Q : Et si un capteur envoie des données invalides ?**
R : Le payload est validé : un message mal formé est ignoré et écrit dans les logs, sans faire planter le backend.

---

## 7. Sécurité

**Q : Comment fonctionne l'authentification ?**
R : L'utilisateur envoie son email et son mot de passe. Le central vérifie le hash bcrypt et renvoie un jeton JWT signé, valable 8 h. Le frontend joint ce jeton à chaque requête.

**Q : Pourquoi bcrypt ?**
R : C'est un algorithme de hachage volontairement lent, avec un sel aléatoire. Même si la base fuitait, retrouver les mots de passe serait très coûteux.

**Q : C'est quoi un JWT ? Ses limites ?**
R : C'est un jeton signé qui contient l'identité de l'utilisateur et une date d'expiration. Le serveur vérifie la signature sans stocker de session. Sa limite : on ne peut pas le révoquer facilement. Nous avons contourné ce problème : désactiver un compte ou changer son rôle invalide immédiatement ses jetons.

**Q : Comment vous protégez-vous des attaques par force brute ?**
R : Après 5 échecs, la connexion est bloquée 15 minutes. Le message d'erreur est le même pour un email inconnu et pour un mauvais mot de passe, pour ne pas révéler quels comptes existent.

**Q : Un gestionnaire peut-il voir un autre pays en modifiant l'URL ou la requête ?**
R : Non. Les droits sont vérifiés **côté serveur** à chaque requête : il reçoit une erreur 403. Masquer les boutons dans l'interface n'est qu'un confort, pas une sécurité. Des tests vérifient ce cas.

**Q : Comment gérez-vous les secrets ?**
R : Les secrets (clé JWT, SMTP, jeton interne) sont dans `.env`, ignoré par Git. Le fichier `.env.example` documente les variables sans valeurs sensibles. En CI, ils iraient dans les Credentials Jenkins.

**Q : Qu'est-ce qui manque pour la production ?**
R :
- HTTPS (certificat sur Nginx) ;
- MQTT authentifié et chiffré ;
- secrets dans un coffre-fort (Vault, Credentials Jenkins) ;
- sauvegardes de la base ;
- supervision.

---

## 8. Frontend

**Q : Pourquoi React ?**
R : Il est populaire et organisé en composants réutilisables, avec un grand écosystème (React Router pour la navigation). Tailwind permet de styliser vite et de façon cohérente.

**Q : C'est quoi Vite ?**
R : C'est l'outil de build et le serveur de développement : rechargement instantané en développement, fichiers optimisés pour la production.

**Q : Pourquoi Nginx en production ?**
R : Le serveur de Vite est fait pour le développement. Nginx est un serveur web robuste et performant : il sert les fichiers compilés et redirige `/api` vers le central. Le frontend appelle toujours `/api`, que ce soit en développement ou en production.

**Q : Comment le frontend sait-il ce que l'utilisateur a le droit de faire ?**
R : Après la connexion, `/api/auth/me` renvoie le rôle et la liste des permissions. L'interface masque les menus et boutons non autorisés, mais le serveur reste seul juge.

---

## 9. Tests

**Q : Quels tests avez-vous écrits ?**
R : Environ 167 tests automatisés avec pytest : 44 sur le Backend Pays et 123 sur le Backend Central. Ils couvrent :
- les alertes et leurs seuils ;
- la méthode FIFO ;
- les routes de l'API ;
- l'anti-doublon des emails, délai de 6 h compris ;
- l'authentification ;
- les rôles et les permissions par pays ;
- la gestion des utilisateurs ;
- la simulation.

**Q : Tests unitaires ou d'intégration ?**
R : Les deux :
- tests unitaires sur la logique métier (calcul d'alertes, FIFO) ;
- tests d'API qui appellent les routes avec le TestClient de FastAPI ;
- pour le central, de faux backends pays qui testent sa logique de façon isolée.

**Q : Sur quelle base tournent les tests ?**
R : Sur SQLite en mémoire : les tests sont rapides, isolés et repartent de zéro à chaque fois. Un garde-fou empêche de toucher à la base PostgreSQL réelle.

**Q : Comment testez-vous les emails sans en envoyer ?**
R : L'envoi est intercepté : on vérifie la liste des destinataires et des sujets « envoyés », sans contacter de serveur SMTP.

**Q : Donnez un exemple de test.**
R : `test_gestionnaire_refuse_hors_de_son_pays` : un gestionnaire du Brésil essaie de modifier un lot en Équateur, et on vérifie qu'il reçoit une erreur 403. Autre exemple, `test_meme_cause_moins_de_6h_apres_n_est_pas_renvoyee` : on résout une alerte, la même cause revient, et aucun nouvel email ne part.

**Q : Quelle est votre couverture de code ?**
R : Nous n'avons pas encore de mesure chiffrée. Nous avons visé une couverture fonctionnelle des règles métier et de sécurité. On pourrait ajouter `pytest-cov` dans la pipeline pour la mesurer.

**Q : Et le frontend ?**
R : Il est vérifié par ESLint et par un build de production. Des tests de composants (Vitest, Testing Library) ou de bout en bout (Playwright) font partie des améliorations prévues.

---

## 10. CI/CD et Jenkins

**Q : C'est quoi la CI/CD ?**
R :
- **CI** : à chaque modification, le code est automatiquement récupéré, installé, testé et analysé, pour détecter les erreurs tout de suite.
- **CD** : si tout est vert, l'application est construite et déployée automatiquement, ou après une validation.

**Q : Décrivez votre pipeline.**
R : C'est une pipeline Jenkins déclarative, écrite dans le `Jenkinsfile` :
1. **Checkout** du code ;
2. **Setup Python** : un environnement virtuel et les dépendances pour chaque backend ;
3. **Test** : pytest sur les deux backends ;
4. **Qualité** : Ruff sur les deux backends ;
5. à la fin, toujours : publication et archivage des rapports JUnit.

**Q : Pourquoi Jenkins ?**
R : C'est un outil open source, très répandu en entreprise, avec de nombreux plugins (JUnit, Git). Et la pipeline est versionnée avec le code (*pipeline as code*).

**Q : Comment la pipeline se déclenche-t-elle ?**
R : Manuellement avec « Build Now », ou automatiquement par Poll SCM (Jenkins vérifie le dépôt toutes les 5 minutes) ou par un webhook GitHub à chaque push.

**Q : Que se passe-t-il si un test échoue ?**
R : La pipeline s'arrête et passe en rouge, avec l'étape fautive indiquée. Le rapport JUnit montre exactement quel test a échoué. On ne livre pas un code cassé.

**Q : Où est la preuve que la pipeline tourne ?**
R : Dans Jenkins :
- Stage View ;
- Console Output horodatée ;
- onglet Test Result (nombre de tests, durée) ;
- graphe de tendance ;
- fichiers `junit.xml` archivés.

**Q : Avez-vous du déploiement continu ?**
R : Pas encore automatisé : le déploiement se fait avec `docker compose up --build`. Le plan cible ajoute :
- le build et le tag des images Docker avec le numéro de build ;
- l'envoi vers un registre ;
- un déploiement automatique en recette avec smoke test ;
- un déploiement en production après validation manuelle, avec retour arrière possible.

**Q : C'est quoi Ruff ?**
R : C'est un linter Python très rapide, équivalent de flake8. Il détecte les erreurs, le code mort, les imports inutiles et les problèmes de style.

---

## 11. Docker

**Q : Pourquoi Docker ?**
R : Pour que toute l'application (bases, broker, backends, Node-RED, frontend) se lance en une commande, de façon identique sur toutes les machines. On évite ainsi le « ça marche chez moi ».

**Q : Différence entre une image et un conteneur ?**
R : L'image est le modèle figé, construit à partir du Dockerfile. Le conteneur est une instance de cette image en cours d'exécution. Par exemple, nous avons une image « backend pays » et trois conteneurs.

**Q : Comment les services communiquent-ils ?**
R : Par un réseau Docker interne, avec les noms de service comme adresses (`central`, `mosquitto`, `postgres`). Seuls les ports utiles sont exposés.

**Q : Les données survivent-elles à un redémarrage ?**
R : Oui, PostgreSQL utilise un volume Docker (`pgdata`). L'état de Node-RED est aussi persisté.

**Q : Les outils de test sont-ils dans les images de production ?**
R : Non. Ils sont dans `requirements-dev.txt`, qui n'est pas installé dans les images de production.

---

## 12. Questions pièges

**Q : Si deux mesures hors seuil arrivent exactement en même temps, combien d'alertes ?**
R : Une seule. L'index unique partiel en base fait échouer la deuxième insertion, et aucun email n'est envoyé pour elle. Un test le vérifie.

**Q : Une mesure exactement égale à la borne déclenche-t-elle une alerte ?**
R : Non, les bornes sont incluses. C'est testé.

**Q : Un admin peut-il se supprimer lui-même ?**
R : Non. Un admin ne peut ni se supprimer, ni se désactiver, ni se rétrograder, et il reste toujours au moins un admin actif.

**Q : Si on change le rôle d'un utilisateur connecté, garde-t-il ses anciens droits jusqu'à l'expiration du jeton ?**
R : Non, le changement prend effet immédiatement. C'est testé.

**Q : Que se passe-t-il si le simulateur est arrêté ?**
R : Plus aucune mesure n'arrive, mais l'application continue de fonctionner : l'historique, les lots et les alertes restent consultables. Le central renvoie une erreur claire (503) sur la page de simulation.

**Q : Pourquoi ne pas mettre toute la logique dans Node-RED ?**
R : Node-RED est pratique pour des flux simples et visuels. Mais la logique métier (règles, base de données, droits, tests automatisés) est plus fiable et plus testable dans du code versionné et couvert par la CI.
