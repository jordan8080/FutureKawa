import { useState } from 'react'
import { useAuth } from '../auth/AuthContext'
import { Button } from '../components/ui/Button'

const inputCls =
  'w-full text-sm bg-gray-800 border border-gray-700 text-gray-200 rounded-lg px-3 py-2 focus:outline-none focus:border-amber-500'

export function LoginPage() {
  const { login } = useAuth()
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const handleSubmit = async (e) => {
    e.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      await login(email, password)
    } catch (err) {
      setError(err.message)
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-gray-950 flex items-center justify-center p-6">
      <div className="w-full max-w-sm">
        <div className="flex items-center gap-3 mb-8 justify-center">
          <div className="w-11 h-11 bg-amber-500 rounded-xl flex items-center justify-center text-gray-950 font-black text-xl">
            FK
          </div>
          <div>
            <p className="text-white font-semibold leading-none">FutureKawa</p>
            <p className="text-gray-500 text-xs mt-1">Suivi des stocks</p>
          </div>
        </div>

        <form onSubmit={handleSubmit} className="bg-gray-900 border border-gray-800 rounded-xl p-6 space-y-4">
          <div>
            <h1 className="text-lg font-semibold text-white">Connexion</h1>
            <p className="text-xs text-gray-500 mt-0.5">Accès réservé aux comptes FutureKawa</p>
          </div>

          <label className="block text-xs text-gray-400 space-y-1">
            Email
            <input type="email" className={inputCls} value={email} autoComplete="username"
              onChange={e => setEmail(e.target.value)} required autoFocus />
          </label>
          <label className="block text-xs text-gray-400 space-y-1">
            Mot de passe
            <input type="password" className={inputCls} value={password} autoComplete="current-password"
              onChange={e => setPassword(e.target.value)} required />
          </label>

          {error && <p className="text-xs text-red-400">{error}</p>}

          <Button type="submit" variant="primary" className="w-full justify-center" disabled={submitting}>
            {submitting ? 'Connexion…' : 'Se connecter'}
          </Button>
        </form>
      </div>
    </div>
  )
}
