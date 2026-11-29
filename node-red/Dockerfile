FROM nodered/node-red:4.0

# Le nœud email n'est pas inclus dans l'image officielle : on l'ajoute.
RUN npm install node-red-node-email

# Flux pré-configuré (copié dans le volume /data au premier démarrage).
COPY --chown=node-red:node-red flows.json /data/flows.json

# Réglages (contexte persistant pour l'anti-doublon des emails). Placé HORS de
# /data pour s'appliquer aussi aux volumes déjà existants.
COPY --chown=node-red:node-red settings.js /usr/src/node-red/futurekawa-settings.js

# Arguments ajoutés à la commande node-red de l'entrypoint officiel.
CMD ["--settings", "/usr/src/node-red/futurekawa-settings.js"]
