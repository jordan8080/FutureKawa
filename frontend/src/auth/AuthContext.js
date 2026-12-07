import { createContext, useContext } from 'react'

export const AuthContext = createContext(null)

export const ROLE_LABELS = {
  admin: 'Administrateur',
  gestionnaire: 'Gestionnaire',
  utilisateur: 'Utilisateur',
}

// Miroir de COUNTRY_SCOPED côté serveur : un gestionnaire n'a ces droits que
// sur son pays. Sert uniquement à masquer les actions dans l'interface — le
// serveur reste seul juge (il refuse toute requête non autorisée).
const COUNTRY_SCOPED = new Set(['lots:write', 'warehouses:write', 'alerts:resolve'])

export function userCan(user, permission, country) {
  if (!user?.permissions?.includes(permission)) return false
  if (COUNTRY_SCOPED.has(permission) && user.role === 'gestionnaire') {
    return country != null && country === user.country
  }
  return true
}

// Miroir de visible_countries() côté serveur : l'admin voit tous les pays ; un
// gestionnaire (ou un utilisateur rattaché à un pays) ne voit que le sien.
export function userCanView(user, country) {
  if (!user || !country) return false
  if (user.role === 'admin') return true
  if (user.role === 'gestionnaire' || user.country) return country === user.country
  return true
}

export function useAuth() {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth doit être utilisé dans <AuthProvider>')
  return ctx
}
