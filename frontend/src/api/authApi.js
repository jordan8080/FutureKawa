import { apiRequest, tokenStore } from './client'

const USE_MOCK = !import.meta.env.VITE_API_BASE_URL
const delay = (ms = 300) => new Promise(r => setTimeout(r, ms))

// Mode maquette (sans backend) : un administrateur fictif.
const MOCK_USER = {
  id: 1, email: 'admin@futurekawa.com', fullName: 'Administrateur (démo)', role: 'admin',
  country: null, isActive: true, createdAt: new Date().toISOString(),
  permissions: ['alerts:resolve', 'countries:manage', 'data:read', 'lots:write', 'users:manage', 'warehouses:write'],
}

export const authApi = {
  login: async (email, password) => {
    if (USE_MOCK) { await delay(); tokenStore.set('mock'); return MOCK_USER }
    const data = await apiRequest('/api/auth/login', {
      method: 'POST', body: { email, password }, skipAuthRedirect: true,
    })
    tokenStore.set(data.accessToken)
    return data.user
  },

  logout: () => tokenStore.clear(),

  hasSession: () => Boolean(tokenStore.get()),

  me: async () => {
    if (USE_MOCK) { await delay(100); return MOCK_USER }
    return apiRequest('/api/auth/me')
  },

  updateProfile: async (fullName) => {
    if (USE_MOCK) { await delay(); return { ...MOCK_USER, fullName } }
    return apiRequest('/api/auth/me', { method: 'PATCH', body: { fullName } })
  },

  changePassword: async (currentPassword, newPassword) => {
    if (USE_MOCK) { await delay(); return MOCK_USER }
    const data = await apiRequest('/api/auth/me/password', {
      method: 'POST', body: { currentPassword, newPassword }, skipAuthRedirect: true,
    })
    tokenStore.set(data.accessToken) // les autres sessions sont invalidées
    return data.user
  },

  roles: async () => {
    if (USE_MOCK) {
      return [
        { id: 'admin', label: 'Administrateur' },
        { id: 'gestionnaire', label: 'Gestionnaire' },
        { id: 'utilisateur', label: 'Utilisateur' },
      ]
    }
    return apiRequest('/api/auth/roles')
  },
}
