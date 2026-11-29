-- Une base par pays (exécuté au premier démarrage de Postgres).
CREATE DATABASE futurekawa_brazil;
CREATE DATABASE futurekawa_ecuador;
CREATE DATABASE futurekawa_colombia;
-- Base du central : comptes utilisateurs (créée aussi au démarrage du central
-- si absente, pour les volumes Postgres initialisés avant son ajout).
CREATE DATABASE futurekawa_central;
