# Script de parole — Présentation FutureKawa

## Slide 1 — Titre

Bonjour à tous. Nous allons vous présenter notre projet FutureKawa : une plateforme de suivi des stocks de café vert et de surveillance des conditions de stockage dans nos entrepôts au Brésil, en Équateur et en Colombie. Nous l'avons réalisé à trois, sous l'encadrement de Monsieur Didier Nakache. Avant d'entrer dans le détail, nous allons nous présenter rapidement.

Je m'appelle Mbarek Lamin, je suis étudiant en Mastère EISI. Sur ce projet, j'ai principalement travaillé sur le backend.

> Transition : Avant d'entrer dans les détails techniques, voyons d'abord la base de données, qui sert de fondation à notre projet.

## Slide 12 — Base de données (MCD)

Voici le modèle conceptuel de données, ou MCD. On y retrouve six entités principales : le pays, l'exploitation, l'entrepôt, le lot, la mesure et l'alerte.

Chaque pays possède ses exploitations et ses entrepôts. Chaque entrepôt stocke des lots de café et est équipé de capteurs IoT, qui envoient régulièrement des mesures de température et d'humidité.

Les alertes peuvent naître de deux façons :
- une mesure hors des seuils déclenche une alerte sur l'**entrepôt** ;
- un lot stocké depuis trop longtemps, plus d'un an, déclenche une alerte sur le **lot**.

Point important : chaque pays a sa propre base de données. Les données du Brésil restent dans la base du Brésil, et c'est pareil pour l'Équateur et la Colombie.

> Transition : Maintenant que la base de données est posée, regardons comment notre backend est organisé.

## Slide 13 — Backend : séparation

Notre backend est séparé en deux parties.

D'un côté, il y a le **Backend Pays**, déployé au Brésil, en Équateur et en Colombie. Il reçoit les mesures des capteurs, les enregistre dans la base de son pays et déclenche les alertes.

De l'autre, il y a le **Backend Central**, situé au siège. Il rassemble les données de tous les pays et les présente au frontend.

> Transition : Regardons de plus près le fonctionnement du Backend Pays.

## Slide 14 — Backend Pays

Le Backend Pays n'est pas trois applications différentes, mais une seule application lancée trois fois, avec une variable qui indique le pays concerné.

Cette variable détermine :
- la base de données utilisée ;
- les seuils propres à chaque pays. Par exemple, 29 °C et 55 % d'humidité au Brésil, 26 °C et 80 % en Colombie, avec une tolérance de plus ou moins 3 °C et 2 %.

Une mesure qui sort de ces seuils crée une alerte, et les lots de l'entrepôt passent en statut « alerte ».

Le Backend Pays s'abonne aussi au broker MQTT pour recevoir les mesures des capteurs. Il vérifie régulièrement l'âge des lots et envoie les emails d'alerte.

> Transition : Voyons maintenant le rôle du Backend Central, de l'autre côté de l'architecture.

## Slide 15 — Backend Central

Le Backend Central ne stocke aucune donnée métier : ni lots, ni mesures, ni alertes. Il a seulement une petite base pour les comptes utilisateurs et leurs rôles.

Son rôle :
- recevoir les requêtes du frontend ;
- vérifier que l'utilisateur a le droit de faire cette action ;
- interroger le bon Backend Pays, ou les trois en même temps ;
- regrouper les réponses avant de les renvoyer au frontend.

> Transition : Pour illustrer ce fonctionnement, voici quelques exemples de routes de notre API.

## Slide 16 — Exemples de routes API

Voici quelques routes du Backend Central :
- la liste des lots d'un pays triés selon la méthode FIFO ;
- la création d'un nouveau lot ;
- un tableau de bord qui regroupe les chiffres de tous les pays.

Chaque route du central relaie la demande au Backend Pays concerné. Par exemple, quand on supprime un lot, le frontend appelle le central, qui vérifie les droits puis transmet la suppression au Backend Pays, celui qui détient réellement le lot.

> Transition : Justement, parlons plus en détail de la méthode FIFO qu'on vient de mentionner.

## Slide 17 — Règles métier : la méthode FIFO

Nous appliquons la méthode FIFO, « premier entré, premier sorti » : les lots les plus anciens doivent sortir en premier. Cette route renvoie donc les lots d'un pays triés du plus ancien au plus récent, pour aider à prioriser les expéditions.

C'est d'autant plus important qu'un lot stocké depuis plus d'un an est considéré comme périmé et déclenche une alerte.

> Transition : Avant de passer au frontend, voyons comment on sécurise l'accès à ces données, avec la gestion des utilisateurs et l'envoi des emails d'alerte.

## Slide 18 — Sécurité : gestion des utilisateurs et anti-doublon des emails

L'accès à la plateforme est protégé par une connexion, et chaque utilisateur a un rôle précis :
- l'**administrateur** voit et modifie les données de tous les pays, et il est le seul à gérer les comptes utilisateurs ;
- le **gestionnaire** ne voit que son propre pays, et ne peut modifier que les lots, les entrepôts et les alertes de ce pays ;
- l'**utilisateur** a un accès en lecture seule.

Ces droits sont vérifiés par le serveur à chaque requête, pas seulement masqués dans l'interface.

Pour se connecter, l'utilisateur envoie son email et son mot de passe. Le mot de passe n'est jamais stocké en clair : il est haché. Si les identifiants sont corrects, l'utilisateur reçoit un jeton valable huit heures, qui prouve son identité à chaque requête suivante. Après cinq tentatives ratées, la connexion est bloquée pendant quinze minutes, pour se protéger des attaques par force brute.

Enfin, pour ne pas envoyer plusieurs fois le même email d'alerte, nous appliquons trois règles :
1. Il ne peut exister qu'une seule alerte active pour une même cause, par exemple « température de l'entrepôt 1 ». Même si plusieurs mesures hors seuil arrivent, une seule alerte est créée, jusqu'à ce qu'un gestionnaire ou l'administrateur la résolve.
2. Chaque alerte n'est envoyée qu'une seule fois à chaque destinataire.
3. Si la même cause se reproduit dans les six heures suivant un envoi, même après résolution, l'alerte est bien créée, mais aucun nouvel email n'est envoyé.

> Transition : Maintenant, voyons comment le frontend communique avec ce backend.

## Slide 19 — Frontend : communication avec le backend

Le frontend ne communique qu'avec le Backend Central, jamais directement avec les Backends Pays. C'est le central qui parle aux backends du Brésil, de l'Équateur et de la Colombie. Le frontend n'a donc qu'une seule adresse à connaître, et toutes les vérifications de sécurité se font au même endroit.

> Transition : Voyons comment cette communication est mise en place techniquement, en développement et en production.

## Slide 20 — Frontend : communication avec le backend (dev / prod)

En développement, on utilise Vite, notre outil de build et serveur de développement. Il a un proxy qui redirige les appels du frontend vers le Backend Central. C'est simple et rapide à configurer.

En production, on utilise un proxy Nginx, car le serveur de Vite ne sert qu'au développement. Nginx sert les fichiers du site et redirige les appels vers le Backend Central. C'est un serveur robuste, adapté à un vrai déploiement.

Dans les deux cas, le frontend appelle simplement une route `/api`, sans rien changer dans le code.

> Transition : Maintenant que l'architecture est claire, voyons à quoi ressemble concrètement notre interface.

## Slide 21 — Exemples de vues

Voici quelques exemples d'interface :
- un **tableau de bord global**, avec le nombre de lots en stock, les alertes actives et le taux de conformité ;
- une **page dédiée aux alertes**, avec le détail de chaque alerte et sa gravité, et la possibilité de la résoudre ;
- une **vue par pays**, qui montre les entrepôts et leurs conditions actuelles de température et d'humidité.
