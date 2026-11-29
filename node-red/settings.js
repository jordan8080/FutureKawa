// Réglages Node-RED de FutureKawa (chargés via --settings, cf. Dockerfile).
// Les clés absentes prennent les valeurs par défaut de Node-RED.
module.exports = {
  uiPort: process.env.PORT || 1880,
  flowFile: 'flows.json',
  flowFilePretty: true,

  // Contexte persistant 'file' : l'état anti-doublon des alertes (alertes déjà
  // envoyées par destinataire) survit à un redémarrage de Node-RED, qui ne
  // renvoie donc pas une alerte déjà notifiée. Écriture disque chaque seconde.
  contextStorage: {
    default: { module: 'memory' },
    file: { module: 'localfilesystem', config: { flushInterval: 1 } },
  },

  logging: {
    console: { level: 'info', metrics: false, audit: false },
  },

  editorTheme: {
    projects: { enabled: false },
  },
}
