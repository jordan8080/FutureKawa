const API_BASE_URL = import.meta.env.VITE_API_BASE_URL

// Jeton de session (JWT) renvoyé par /api/auth/login.
const TOKEN_KEY = 'fk_token'

export const tokenStore = {
  get: () => {
    try { return localStorage.getItem(TOKEN_KEY) } catch { return null }
  },
  set: (token) => {
    try { localStorage.setItem(TOKEN_KEY, token) } catch { /* stockage indisponible */ }
  },
  clear: () => {
    try { localStorage.removeItem(TOKEN_KEY) } catch { /* stockage indisponible */ }
  },
}

// Émis quand le serveur refuse la session (401) : l'AuthProvider déconnecte.
export const UNAUTHORIZED_EVENT = 'fk:unauthorized'

export async function apiRequest(path, options = {}) {
  if (!API_BASE_URL) {
    throw new Error('VITE_API_BASE_URL non configuré')
  }

  const token = tokenStore.get()
  const res = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers: {
      'Content-Type': 'application/json',
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      ...options.headers,
    },
    body: options.body ? JSON.stringify(options.body) : undefined,
  })

  if (!res.ok) {
    const err = await res.json().catch(() => ({ message: `HTTP ${res.status}` }))
    if (res.status === 401 && token && !options.skipAuthRedirect) {
      tokenStore.clear()
      window.dispatchEvent(new Event(UNAUTHORIZED_EVENT))
    }
    const error = new Error(err.message || `HTTP ${res.status}`)
    error.status = res.status
    throw error
  }

  return res.json()
}
