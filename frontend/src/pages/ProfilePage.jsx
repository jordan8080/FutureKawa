import { useState } from 'react'
import { authApi } from '../api'
import { useAuth, ROLE_LABELS } from '../auth/AuthContext'
import { Button } from '../components/ui/Button'
import { COUNTRIES_CONFIG } from '../data/mockData'
import { formatDateTime } from '../utils/statusUtils'

const inputCls =
  'w-full text-sm bg-gray-800 border border-gray-700 text-gray-200 rounded-lg px-3 py-2 focus:outline-none focus:border-amber-500'

const PERMISSION_LABELS = {
  'data:read': 'Consulter les stocks, capteurs et alertes',
  'lots:write': 'Créer, modifier et supprimer des lots',
  'warehouses:write': 'Créer et supprimer des entrepôts',
  'alerts:resolve': 'Résoudre les alertes',
  'countries:manage': 'Gérer le registre des pays',
  'users:manage': 'Gérer les utilisateurs',
}

function Feedback({ msg }) {
  if (!msg) return null
  return <p className={`text-xs ${msg.ok ? 'text-emerald-400' : 'text-red-400'}`}>{msg.text}</p>
}

export function ProfilePage() {
  const { user, setUser } = useAuth()
  const [fullName, setFullName] = useState(user.fullName)
  const [profileMsg, setProfileMsg] = useState(null)
  const [pwd, setPwd] = useState({ current: '', next: '', confirm: '' })
  const [pwdMsg, setPwdMsg] = useState(null)

  const country = user.country ? COUNTRIES_CONFIG[user.country] : null

  const saveProfile = async (e) => {
    e.preventDefault()
    setProfileMsg(null)
    try {
      setUser(await authApi.updateProfile(fullName))
      setProfileMsg({ ok: true, text: 'Profil mis à jour.' })
    } catch (err) {
      setProfileMsg({ ok: false, text: err.message })
    }
  }

  const changePassword = async (e) => {
    e.preventDefault()
    setPwdMsg(null)
    if (pwd.next !== pwd.confirm) {
      setPwdMsg({ ok: false, text: 'Les deux mots de passe ne correspondent pas.' })
      return
    }
    try {
      setUser(await authApi.changePassword(pwd.current, pwd.next))
      setPwd({ current: '', next: '', confirm: '' })
      setPwdMsg({ ok: true, text: 'Mot de passe modifié. Vos autres sessions ont été déconnectées.' })
    } catch (err) {
      setPwdMsg({ ok: false, text: err.message })
    }
  }

  return (
    <div className="max-w-3xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Mon profil</h1>
        <p className="text-gray-500 text-sm mt-1">Informations du compte et droits d'accès</p>
      </div>

      <div className="bg-gray-900 border border-gray-800 rounded-xl p-5 grid grid-cols-1 md:grid-cols-3 gap-4 text-sm">
        <div>
          <p className="text-xs text-gray-500">Email</p>
          <p className="text-white font-medium break-all">{user.email}</p>
        </div>
        <div>
          <p className="text-xs text-gray-500">Rôle</p>
          <p className="text-white font-medium">{ROLE_LABELS[user.role] ?? user.role}</p>
        </div>
        <div>
          <p className="text-xs text-gray-500">Pays géré</p>
          <p className="text-white font-medium">{country ? `${country.emoji} ${country.name}` : 'Tous les pays'}</p>
        </div>
        {user.lastLoginAt && (
          <div className="md:col-span-3">
            <p className="text-xs text-gray-500">Dernière connexion</p>
            <p className="text-gray-300">{formatDateTime(user.lastLoginAt)}</p>
          </div>
        )}
      </div>

      <div className="bg-gray-900 border border-gray-800 rounded-xl p-5">
        <h2 className="text-base font-semibold text-white mb-3">Mes permissions</h2>
        <ul className="space-y-1.5 text-sm">
          {Object.entries(PERMISSION_LABELS).map(([perm, label]) => {
            const ok = user.permissions.includes(perm)
            const scoped = ok && user.role === 'gestionnaire' && ['lots:write', 'warehouses:write', 'alerts:resolve'].includes(perm)
            return (
              <li key={perm} className={ok ? 'text-gray-200' : 'text-gray-600 line-through'}>
                {ok ? '✓' : '✕'} {label}{scoped && country ? ` (${country.name} uniquement)` : ''}
              </li>
            )
          })}
        </ul>
      </div>

      <form onSubmit={saveProfile} className="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-3">
        <h2 className="text-base font-semibold text-white">Informations</h2>
        <label className="block text-xs text-gray-400 space-y-1">
          Nom complet
          <input className={inputCls} value={fullName} onChange={e => setFullName(e.target.value)} required maxLength={120} />
        </label>
        <Feedback msg={profileMsg} />
        <Button type="submit" variant="primary" size="sm">Enregistrer</Button>
      </form>

      <form onSubmit={changePassword} className="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-3">
        <h2 className="text-base font-semibold text-white">Changer de mot de passe</h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
          <label className="block text-xs text-gray-400 space-y-1">
            Mot de passe actuel
            <input type="password" className={inputCls} value={pwd.current} autoComplete="current-password"
              onChange={e => setPwd(p => ({ ...p, current: e.target.value }))} required />
          </label>
          <label className="block text-xs text-gray-400 space-y-1">
            Nouveau mot de passe
            <input type="password" className={inputCls} value={pwd.next} autoComplete="new-password"
              onChange={e => setPwd(p => ({ ...p, next: e.target.value }))} required minLength={8} />
          </label>
          <label className="block text-xs text-gray-400 space-y-1">
            Confirmation
            <input type="password" className={inputCls} value={pwd.confirm} autoComplete="new-password"
              onChange={e => setPwd(p => ({ ...p, confirm: e.target.value }))} required minLength={8} />
          </label>
        </div>
        <p className="text-xs text-gray-600">8 caractères minimum, dont au moins une lettre et un chiffre.</p>
        <Feedback msg={pwdMsg} />
        <Button type="submit" variant="primary" size="sm">Modifier le mot de passe</Button>
      </form>
    </div>
  )
}
