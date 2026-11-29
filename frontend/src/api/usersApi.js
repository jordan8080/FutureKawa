import { apiRequest } from './client'

const USE_MOCK = !import.meta.env.VITE_API_BASE_URL
const delay = (ms = 300) => new Promise(r => setTimeout(r, ms))

const MOCK_USERS = [
  { id: 1, email: 'admin@futurekawa.com', fullName: 'Administrateur (démo)', role: 'admin', country: null, isActive: true, createdAt: new Date().toISOString() },
]

// Administration des comptes — réservée aux administrateurs (vérifié côté serveur).
export const usersApi = {
  getAll: async () => {
    if (USE_MOCK) { await delay(); return [...MOCK_USERS] }
    return apiRequest('/api/users')
  },

  create: async (data) => {
    if (USE_MOCK) {
      await delay()
      const u = { ...data, id: Date.now(), isActive: true, createdAt: new Date().toISOString() }
      delete u.password
      MOCK_USERS.push(u)
      return u
    }
    return apiRequest('/api/users', { method: 'POST', body: data })
  },

  update: async (id, data) => {
    if (USE_MOCK) {
      await delay()
      const u = MOCK_USERS.find(x => x.id === id)
      if (u) Object.assign(u, data)
      return u
    }
    return apiRequest(`/api/users/${id}`, { method: 'PATCH', body: data })
  },

  remove: async (id) => {
    if (USE_MOCK) {
      await delay()
      const i = MOCK_USERS.findIndex(x => x.id === id)
      if (i >= 0) MOCK_USERS.splice(i, 1)
      return { ok: true, id }
    }
    return apiRequest(`/api/users/${id}`, { method: 'DELETE' })
  },
}
