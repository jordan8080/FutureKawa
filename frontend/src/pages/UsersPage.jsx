import { useState, useEffect, useCallback } from 'react'
import { usersApi } from '../api'
import { useAuth, ROLE_LABELS } from '../auth/AuthContext'
import { Button } from '../components/ui/Button'
import { PageLoader } from '../components/ui/LoadingSpinner'
import { COUNTRIES_CONFIG } from '../data/mockData'
import { formatDateTime } from '../utils/statusUtils'

const inputCls =
  'w-full text-sm bg-gray-800 border border-gray-700 text-gray-200 rounded-lg px-3 py-2 focus:outline-none focus:border-amber-500'
const selectCls =
  'text-xs bg-gray-800 border border-gray-700 text-gray-300 rounded-lg px-2 py-1.5 focus:outline-none focus:border-amber-500'

const countries = Object.values(COUNTRIES_CONFIG)
const ROLES = Object.keys(ROLE_LABELS)
const EMPTY = { email: '', fullName: '', role: 'utilisateur', country: '', password: '' }

const ROLE_BADGE = {
  admin: 'bg-amber-400/10 text-amber-300 border-amber-400/30',
  gestionnaire: 'bg-sky-400/10 text-sky-300 border-sky-400/30',
  utilisateur: 'bg-gray-700/40 text-gray-300 border-gray-600',
}

function CountrySelect({ value, onChange, className = selectCls, required = false }) {
  return (
    <select value={value ?? ''} onChange={e => onChange(e.target.value || null)} className={className} required={required}>
      <option value="">— Pays —</option>
      {countries.map(c => <option key={c.id} value={c.id}>{c.emoji} {c.name}</option>)}
    </select>
  )
}

function NewUserForm({ onCreated, onCancel }) {
  const [form, setForm] = useState(EMPTY)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const set = (k, v) => setForm(f => ({ ...f, [k]: v }))

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setSaving(true)
    try {
      await usersApi.create({ ...form, country: form.role === 'gestionnaire' ? form.country : null })
      onCreated()
    } catch (err) {
      setError(err.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="bg-gray-800/40 border border-gray-700 rounded-xl p-4 grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
      <label className="text-xs text-gray-400 space-y-1">
        Email
        <input type="email" className={inputCls} value={form.email} onChange={e => set('email', e.target.value)} required />
      </label>
      <label className="text-xs text-gray-400 space-y-1">
        Nom complet
        <input className={inputCls} value={form.fullName} onChange={e => set('fullName', e.target.value)} required maxLength={120} />
      </label>
      <label className="text-xs text-gray-400 space-y-1">
        Rôle
        <select className={inputCls} value={form.role} onChange={e => set('role', e.target.value)}>
          {ROLES.map(r => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
        </select>
      </label>
      <label className="text-xs text-gray-400 space-y-1">
        Pays géré
        {form.role === 'gestionnaire'
          ? <CountrySelect value={form.country} onChange={v => set('country', v ?? '')} className={inputCls} required />
          : <input className={inputCls} value="Tous les pays" disabled />}
      </label>
      <label className="text-xs text-gray-400 space-y-1">
        Mot de passe initial
        <input type="password" className={inputCls} value={form.password} autoComplete="new-password"
          onChange={e => set('password', e.target.value)} required minLength={8} />
      </label>
      <div className="md:col-span-2 lg:col-span-5 flex items-center gap-2">
        <Button type="submit" variant="primary" size="sm" disabled={saving}>{saving ? 'Création…' : 'Créer le compte'}</Button>
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>Annuler</Button>
        {error && <p className="text-xs text-red-400">{error}</p>}
        <span className="text-xs text-gray-600 ml-auto">8 caractères min., au moins une lettre et un chiffre</span>
      </div>
    </form>
  )
}

function UserRow({ u, isSelf, onChange, onDelete }) {
  const country = u.country ? COUNTRIES_CONFIG[u.country] : null

  const changeRole = (role) => {
    if (role === 'gestionnaire') {
      // Un gestionnaire doit avoir un pays : on propose le premier par défaut.
      onChange(u, { role, country: u.country ?? countries[0]?.id })
    } else {
      onChange(u, { role, country: null })
    }
  }

  const resetPassword = () => {
    const password = window.prompt(`Nouveau mot de passe pour ${u.email} :`)
    if (password) onChange(u, { password })
  }

  return (
    <tr className={u.isActive ? '' : 'opacity-50'}>
      <td className="px-4 py-3">
        <p className="text-sm text-white font-medium">{u.fullName}{isSelf && <span className="text-xs text-gray-500"> (vous)</span>}</p>
        <p className="text-xs text-gray-500">{u.email}</p>
      </td>
      <td className="px-4 py-3">
        {isSelf ? (
          <span className={`text-xs px-2 py-0.5 rounded border ${ROLE_BADGE[u.role]}`}>{ROLE_LABELS[u.role]}</span>
        ) : (
          <select value={u.role} onChange={e => changeRole(e.target.value)} className={selectCls}>
            {ROLES.map(r => <option key={r} value={r}>{ROLE_LABELS[r]}</option>)}
          </select>
        )}
      </td>
      <td className="px-4 py-3 text-sm text-gray-300">
        {u.role === 'gestionnaire'
          ? <CountrySelect value={u.country} onChange={v => v && onChange(u, { country: v })} />
          : <span className="text-xs text-gray-500">{country ? `${country.emoji} ${country.name}` : 'Tous'}</span>}
      </td>
      <td className="px-4 py-3">
        <button
          disabled={isSelf}
          onClick={() => onChange(u, { isActive: !u.isActive })}
          className={`text-xs font-medium ${u.isActive ? 'text-emerald-400' : 'text-gray-500'} ${isSelf ? 'cursor-not-allowed' : 'hover:underline'}`}
          title={isSelf ? 'Vous ne pouvez pas désactiver votre propre compte' : 'Activer / désactiver'}
        >
          {u.isActive ? '● Actif' : '○ Désactivé'}
        </button>
      </td>
      <td className="px-4 py-3 text-xs text-gray-500">{u.lastLoginAt ? formatDateTime(u.lastLoginAt) : 'Jamais'}</td>
      <td className="px-4 py-3 text-right whitespace-nowrap">
        <Button variant="ghost" size="sm" onClick={resetPassword}>Mot de passe</Button>
        {!isSelf && (
          <button onClick={() => onDelete(u)} className="text-gray-600 hover:text-red-400 transition-colors ml-2" title="Supprimer le compte">🗑</button>
        )}
      </td>
    </tr>
  )
}

export function UsersPage() {
  const { user: me } = useAuth()
  const [loading, setLoading] = useState(true)
  const [users, setUsers] = useState([])
  const [showForm, setShowForm] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const reload = useCallback(() => usersApi.getAll().then(setUsers).catch(e => setError(e.message)), [])

  useEffect(() => {
    reload().finally(() => setLoading(false))
  }, [reload])

  const handleChange = async (u, patch) => {
    setError(''); setInfo('')
    try {
      await usersApi.update(u.id, patch)
      if (patch.password) setInfo(`Mot de passe de ${u.email} réinitialisé.`)
      await reload()
    } catch (err) {
      setError(err.message)
    }
  }

  const handleDelete = async (u) => {
    if (!window.confirm(`Supprimer définitivement le compte ${u.email} ?\nAstuce : « Désactiver » conserve l'historique.`)) return
    setError(''); setInfo('')
    try { await usersApi.remove(u.id); await reload() } catch (err) { setError(err.message) }
  }

  if (loading) return <PageLoader />

  const counts = ROLES.map(r => ({ r, n: users.filter(u => u.role === r).length }))

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <div className="flex items-end justify-between gap-4 flex-wrap">
        <div>
          <h1 className="text-2xl font-bold text-white">Utilisateurs</h1>
          <p className="text-gray-500 text-sm mt-1">Comptes, rôles et périmètres d'action</p>
        </div>
        <Button variant="primary" size="sm" onClick={() => setShowForm(s => !s)}>
          {showForm ? 'Fermer' : '+ Utilisateur'}
        </Button>
      </div>

      <div className="grid grid-cols-3 gap-4">
        {counts.map(({ r, n }) => (
          <div key={r} className="bg-gray-900 border border-gray-800 rounded-xl p-4 text-center">
            <p className="text-3xl font-bold text-white">{n}</p>
            <p className="text-xs text-gray-500 mt-1">{ROLE_LABELS[r]}{n > 1 ? 's' : ''}</p>
          </div>
        ))}
      </div>

      <div className="bg-gray-900 border border-gray-800 rounded-xl p-4 text-xs text-gray-400 grid grid-cols-1 md:grid-cols-3 gap-3">
        <p><span className="text-amber-300 font-semibold">Administrateur</span> : tous les droits, sur tous les pays, gestion des comptes et du registre des pays.</p>
        <p><span className="text-sky-300 font-semibold">Gestionnaire</span> : lots, entrepôts et alertes de <em>son</em> pays ; lecture des autres.</p>
        <p><span className="text-gray-200 font-semibold">Utilisateur</span> : consultation seule (stocks, capteurs, alertes).</p>
      </div>

      {showForm && <NewUserForm onCreated={() => { setShowForm(false); reload() }} onCancel={() => setShowForm(false)} />}

      {error && <p className="text-xs text-red-400">{error}</p>}
      {info && <p className="text-xs text-emerald-400">{info}</p>}

      <div className="bg-gray-900 border border-gray-800 rounded-xl overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-gray-800">
              {['Utilisateur', 'Rôle', 'Pays', 'Statut', 'Dernière connexion', ''].map(h => (
                <th key={h} className="text-left text-xs font-medium text-gray-500 uppercase tracking-wider px-4 py-3">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-gray-800/60">
            {users.map(u => (
              <UserRow key={u.id} u={u} isSelf={u.id === me.id} onChange={handleChange} onDelete={handleDelete} />
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
