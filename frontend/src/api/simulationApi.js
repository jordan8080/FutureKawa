import { apiRequest } from './client'

// Pilotage du simulateur de capteurs IoT (via le backend central, admin uniquement).
// mode : 'normal' | 'anomalies' | 'pause' — country : id du pays ou 'all'.
export const simulationApi = {
  getStatus: () => apiRequest('/api/simulation'),

  setMode: (mode, country = 'all') =>
    apiRequest('/api/simulation', { method: 'POST', body: { mode, country } }),

  // type : temperature_high | temperature_low | humidity_high | humidity_low | lot_age
  testAlert: (type, warehouseId) =>
    apiRequest('/api/simulation/test-alert', { method: 'POST', body: { type, warehouseId } }),
}
