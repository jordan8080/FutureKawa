import { useState, useEffect, useCallback, useMemo } from 'react'
import { authApi } from '../api'
import { UNAUTHORIZED_EVENT } from '../api/client'
import { AuthContext, userCan, userCanView } from './AuthContext'

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(authApi.hasSession())

  // Restaure la session au chargement (jeton présent) en interrogeant /me.
  useEffect(() => {
    if (!authApi.hasSession()) return
    authApi.me()
      .then(setUser)
      .catch(() => { authApi.logout(); setUser(null) })
      .finally(() => setLoading(false))
  }, [])

  // Session refusée par le serveur (expirée, compte désactivé…) → déconnexion.
  useEffect(() => {
    const onUnauthorized = () => setUser(null)
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
    return () => window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized)
  }, [])

  const login = useCallback(async (email, password) => {
    const u = await authApi.login(email, password)
    setUser(u)
    return u
  }, [])

  const logout = useCallback(() => {
    authApi.logout()
    setUser(null)
  }, [])

  const value = useMemo(() => ({
    user,
    loading,
    login,
    logout,
    setUser,
    can: (permission, country) => userCan(user, permission, country),
    canView: (country) => userCanView(user, country),
  }), [user, loading, login, logout])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
