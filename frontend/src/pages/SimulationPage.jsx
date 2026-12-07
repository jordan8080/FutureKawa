import { useState, useEffect, useCallback } from 'react'
import { clsx } from 'clsx'
import { PageLoader } from '../components/ui/LoadingSpinner'
import { simulationApi, warehousesApi } from '../api'
import { COUNTRIES_CONFIG } from '../data/mockData'

const MODES = [
  {
    id: 'normal', label: 'Normal', icon: '✅',
    hint: 'Mesures dans les seuils',
    active: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40',
  },
  {
    id: 'anomalies', label: 'Anomalies', icon: '⚠️',
    hint: 'Dépassements aléatoires → alertes + emails',
    active: 'bg-red-500/15 text-red-300 border-red-500/40',
  },
  {
    id: 'pause', label: 'Pause', icon: '⏸',
    hint: 'Aucune mesure envoyée',
    active: 'bg-gray-500/15 text-gray-300 border-gray-500/40',
  },
]
const MODE_BY_ID = Object.fromEntries(MODES.map(m => [m.id, m]))

const TEST_TYPES = [
  { id: 'temperature_high', icon: '🌡️', label: 'Température trop haute' },
  { id: 'temperature_low', icon: '❄️', label: 'Température trop basse' },
  { id: 'humidity_high', icon: '💧', label: 'Humidité trop haute' },
  { id: 'humidity_low', icon: '🏜️', label: 'Humidité trop basse' },
  { id: 'lot_age', icon: '⏰', label: 'Lot périmé (> 365 j)' },
]
const TEST_BY_ID = Object.fromEntries(TEST_TYPES.map(t => [t.id, t]))

function timeAgo(iso) {
  if (!iso) return ''
  const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000))
  return s < 60 ? `il y a ${s} s` : `il y a ${Math.round(s / 60)} min`
}

function ModeButtons({ current, onSelect, busy }) {
  return (
    <div className="grid grid-cols-3 gap-2">
      {MODES.map(m => {
        const isActive = current === m.id
        return (
          <button
            key={m.id}
            type="button"
            disabled={busy || isActive}
            onClick={() => onSelect(m.id)}
            title={m.hint}
            className={clsx(
              'flex flex-col items-center gap-0.5 px-2 py-2.5 rounded-lg border text-xs font-medium transition-all',
              isActive
                ? m.active
                : 'border-gray-700 text-gray-400 hover:text-white hover:bg-gray-800',
              busy && !isActive && 'opacity-50 cursor-wait',
            )}
          >
            <span className="text-base leading-none">{m.icon}</span>
            {m.label}
          </button>
        )
      })}
    </div>
  )
}

function CountrySimulation({ countryId, state, onSelect, busy }) {
  const cfg = COUNTRIES_CONFIG[countryId] ?? { name: countryId, emoji: '🏳️' }
  const mode = MODE_BY_ID[state.mode] ?? MODES[0]
  const tMin = cfg.idealTemp - cfg.toleranceTemp
  const tMax = cfg.idealTemp + cfg.toleranceTemp
  const hMin = cfg.idealHumidity - cfg.toleranceHumidity
  const hMax = cfg.idealHumidity + cfg.toleranceHumidity

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-3">
          <span className="text-3xl">{cfg.emoji}</span>
          <div>
            <h3 className="text-white font-semibold">{cfg.name}</h3>
            {cfg.idealTemp != null && (
              <p className="text-gray-500 text-xs">Seuils : {tMin}–{tMax} °C · {hMin}–{hMax} %</p>
            )}
          </div>
        </div>
        <span className={clsx('text-xs font-medium px-2.5 py-1 rounded-full border whitespace-nowrap', mode.active)}>
          {mode.icon} {mode.label}
        </span>
      </div>

      <ModeButtons current={state.mode} busy={busy} onSelect={m => onSelect(m, countryId)} />

      <div className="space-y-2">
        <p className="text-xs font-semibold text-gray-600 uppercase tracking-widest">Dernières mesures</p>
        {state.warehouses.length === 0 ? (
          <p className="text-gray-600 text-sm">Aucune mesure envoyée pour l’instant.</p>
        ) : state.warehouses.map(w => (
          <div
            key={w.warehouseId}
            className={clsx(
              'flex items-center justify-between gap-3 px-3 py-2 rounded-lg text-sm',
              w.anomaly ? 'bg-red-500/10 border border-red-500/20' : 'bg-gray-800/60',
            )}
          >
            <span className="text-gray-300 font-mono text-xs">{w.warehouseId}</span>
            <span className={clsx('font-semibold tabular-nums', w.anomaly ? 'text-red-300' : 'text-white')}>
              {w.temperature} °C · {w.humidity} %
            </span>
            <span className="text-gray-600 text-xs whitespace-nowrap">
              {w.anomaly && '⚠️ '}{timeAgo(w.at)}
            </span>
          </div>
        ))}
      </div>
    </div>
  )
}

function resultMessage(r) {
  const t = TEST_BY_ID[r.type]
  const where = `${r.warehouseId} (${COUNTRIES_CONFIG[r.country]?.name ?? r.country})`
  if (r.type === 'lot_age') {
    return {
      tone: 'ok',
      text: `${t.icon} Lot de test ${r.lotId} créé comme périmé sur ${where} : alerte « lot périmé » créée et email envoyé.`,
    }
  }
  const measure = r.reading ? ` (${r.reading.temperature} °C · ${r.reading.humidity} %)` : ''
  if (r.alreadyActive) {
    return {
      tone: 'warn',
      text: `${t.icon} Mesure envoyée sur ${where}${measure}, mais une alerte de ce type est déjà active pour cet entrepôt : `
        + 'aucune nouvelle alerte ni email. Résolvez-la d’abord dans la page Alertes.',
    }
  }
  return {
    tone: 'ok',
    text: `${t.icon} Mesure hors seuil envoyée sur ${where}${measure} : l’alerte apparaît dans quelques secondes `
      + '(email envoyé sauf si la même cause a déjà été notifiée il y a moins de 6 h).',
  }
}

function TestAlertPanel() {
  const [warehouses, setWarehouses] = useState([])
  const [warehouseId, setWarehouseId] = useState('')
  const [busy, setBusy] = useState(null)
  const [result, setResult] = useState(null)

  useEffect(() => {
    warehousesApi.getAll()
      .then(list => {
        const sorted = [...list].sort((a, b) => a.id.localeCompare(b.id))
        setWarehouses(sorted)
        setWarehouseId(id => id || sorted[0]?.id || '')
      })
      .catch(() => {})
  }, [])

  const trigger = async (type) => {
    setBusy(type)
    setResult(null)
    try {
      setResult(resultMessage(await simulationApi.testAlert(type, warehouseId)))
    } catch (e) {
      setResult({ tone: 'error', text: e.message })
    } finally {
      setBusy(null)
    }
  }

  const byCountry = Object.values(COUNTRIES_CONFIG)
    .map(c => ({ country: c, items: warehouses.filter(w => w.country === c.id) }))
    .filter(g => g.items.length > 0)

  return (
    <div className="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-4">
      <div>
        <h2 className="text-white font-semibold">Tester une alerte</h2>
        <p className="text-gray-500 text-xs mt-0.5">
          Déclenche un type d’alerte précis sur un entrepôt, en passant par le vrai circuit
          (MQTT → backend pays → alerte → email).
        </p>
      </div>

      <label className="block">
        <span className="text-xs text-gray-400">Entrepôt</span>
        <select
          value={warehouseId}
          onChange={e => setWarehouseId(e.target.value)}
          className="mt-1 w-full bg-gray-800 border border-gray-700 text-gray-200 text-sm rounded-lg px-3 py-2 focus:outline-none focus:ring-2 focus:ring-amber-500/40"
        >
          {byCountry.map(({ country, items }) => (
            <optgroup key={country.id} label={`${country.emoji} ${country.name}`}>
              {items.map(w => (
                <option key={w.id} value={w.id}>{w.name} ({w.id})</option>
              ))}
            </optgroup>
          ))}
        </select>
      </label>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2">
        {TEST_TYPES.map(t => (
          <button
            key={t.id}
            type="button"
            disabled={!warehouseId || busy != null}
            onClick={() => trigger(t.id)}
            className={clsx(
              'flex items-center gap-2 px-3 py-2.5 rounded-lg border border-gray-700 text-sm text-gray-300',
              'hover:text-white hover:bg-gray-800 hover:border-amber-500/40 transition-all',
              (!warehouseId || busy != null) && 'opacity-50 cursor-not-allowed',
            )}
          >
            <span>{busy === t.id ? '⏳' : t.icon}</span>
            <span className="text-left">{t.label}</span>
          </button>
        ))}
      </div>

      {result && (
        <div className={clsx(
          'text-sm rounded-lg px-4 py-3 border',
          result.tone === 'ok' && 'bg-emerald-500/10 border-emerald-500/20 text-emerald-200',
          result.tone === 'warn' && 'bg-amber-500/10 border-amber-500/20 text-amber-200',
          result.tone === 'error' && 'bg-red-500/10 border-red-500/20 text-red-300',
        )}>
          {result.text}
        </div>
      )}
    </div>
  )
}

export function SimulationPage() {
  const [status, setStatus] = useState(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const refresh = useCallback(() => (
    simulationApi.getStatus()
      .then(data => { setStatus(data); setError('') })
      .catch(e => setError(e.message))
  ), [])

  useEffect(() => {
    refresh()
    const id = setInterval(refresh, 5000) // mesures en direct
    return () => clearInterval(id)
  }, [refresh])

  const handleSelect = async (mode, country = 'all') => {
    setBusy(true)
    setError('')
    try {
      setStatus(await simulationApi.setMode(mode, country))
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!status && !error) return <PageLoader />

  const countryIds = Object.keys(status?.countries ?? {})
  const modes = new Set(countryIds.map(c => status.countries[c].mode))
  const globalMode = modes.size === 1 ? [...modes][0] : null

  return (
    <div className="max-w-6xl mx-auto space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Simulation IoT</h1>
        <p className="text-gray-500 text-sm mt-1">
          Réservé aux administrateurs. Pilotez les capteurs simulés (ESP32 + DHT22) de tous les pays :
          une mesure est envoyée par entrepôt toutes les {status?.interval ?? 10} s.
        </p>
      </div>

      {error && (
        <div className="bg-red-500/10 border border-red-500/20 text-red-300 text-sm rounded-lg px-4 py-3">
          {error}
        </div>
      )}

      <TestAlertPanel />

      {countryIds.length > 0 && (
        <div className="bg-gray-900 border border-gray-800 rounded-xl p-5 space-y-3">
          <div>
            <h2 className="text-white font-semibold">Mode de tous les pays</h2>
            <p className="text-gray-500 text-xs">
              {globalMode ? `Mode actuel : ${MODE_BY_ID[globalMode]?.label}` : 'Modes différents selon les pays'}
            </p>
          </div>
          <ModeButtons current={globalMode} busy={busy} onSelect={m => handleSelect(m, 'all')} />
        </div>
      )}

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
        {countryIds.map(c => (
          <CountrySimulation
            key={c}
            countryId={c}
            state={status.countries[c]}
            busy={busy}
            onSelect={handleSelect}
          />
        ))}
      </div>

      <div className="bg-gray-900/60 border border-gray-800 rounded-xl p-4 text-xs text-gray-500 space-y-1">
        <p>
          <span className="text-gray-300 font-medium">Mode anomalies :</span> environ une mesure sur trois
          sort des seuils, au hasard.
        </p>
        <p>
          <span className="text-gray-300 font-medium">Anti-doublon :</span> une seule alerte reste active par
          entrepôt et par cause. Tant qu’elle n’est pas résolue (page Alertes), aucune nouvelle alerte n’est créée.
          Une même cause n’est pas renvoyée par email au même destinataire plus d’une fois en 6 h.
        </p>
        <p>Au démarrage, le simulateur est en mode normal (valeur de <code className="text-gray-400">SIM_MODE</code>).</p>
      </div>
    </div>
  )
}
