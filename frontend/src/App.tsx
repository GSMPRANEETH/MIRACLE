import { useEffect, useRef, useState, type FormEvent } from 'react'
import { Activity, ArrowRight, Ban, ChevronDown, KeyRound, Layers3, Play, RotateCcw, X } from 'lucide-react'
import { ApiError, arrayFrom, post, request, type Analytics, type Anomaly, type Cell, type ChatResult,
  type Detection, type ForecastPoint, type RosStatus, type Snapshot, type Task, type Vehicle } from './api'
import { useWebSocket } from './hooks/useWebSocket'
import { useMQTT } from './hooks/useMQTT'
import { ChatPanel, type RequestEntry } from './components/ChatPanel'
import { CVPanel } from './components/CVPanel'
import { FleetPanel, RegisterVehicle, VehicleDetails } from './components/FleetPanel'
import { KpiBar } from './components/KpiBar'
import { MLPanel } from './components/MLPanel'
import { TaskQueue } from './components/TaskQueue'
import { WarehouseMap } from './components/WarehouseMap'
import { Button } from './components/ui/button'

const cameras = ['cam-1', 'cam-2', 'cam-3']

function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Something went wrong. Please try again.'
}

function App() {
  const [accessKey, setAccessKey] = useState(() => sessionStorage.getItem('miracle-api-key') ?? import.meta.env.VITE_DEMO_API_KEY ?? '')
  const [keyDraft, setKeyDraft] = useState('')
  const [keyRequired, setKeyRequired] = useState(false)
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [vehicles, setVehicles] = useState<Vehicle[]>([])
  const [tasks, setTasks] = useState<Task[]>([])
  const [analytics, setAnalytics] = useState<Analytics | null>(null)
  const [forecast, setForecast] = useState<ForecastPoint[]>([])
  const [anomalies, setAnomalies] = useState<Anomaly[]>([])
  const [detections, setDetections] = useState<Detection[]>([])
  const [ros, setRos] = useState<RosStatus | null>(null)
  const [history, setHistory] = useState<RequestEntry[]>([])
  const [sending, setSending] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [refresh, setRefresh] = useState(0)
  const [selectedVehicle, setSelectedVehicle] = useState<Vehicle | null>(null)
  const [registering, setRegistering] = useState(false)
  const dispatchSequence = useRef(0)
  const selectedVehicleId = selectedVehicle?.id
  const latestEvent = snapshot?.events.at(-1)?.id ?? snapshot?.events.at(-1)?.ts
  const wsStatus = useWebSocket<Snapshot>('/ws/sim', accessKey, (next) => setSnapshot(next))
  const telemetry = useMQTT(accessKey)

  useEffect(() => {
    const controller = new AbortController()
    void request<Snapshot>('/sim', accessKey, { signal: controller.signal }).then((state) => {
      setKeyRequired(false)
      setSnapshot((current) => current === null || state.t > current.t ? state : current)
    }).catch((failure) => {
      if (controller.signal.aborted) return
      if (failure instanceof ApiError && failure.status === 401) setKeyRequired(true)
      else setError(errorMessage(failure))
    })
    return () => controller.abort()
  }, [accessKey])

  useEffect(() => {
    const controller = new AbortController()
    void request<RosStatus>('/ros/topics', accessKey, { signal: controller.signal }).then(setRos).catch(() => {
      if (!controller.signal.aborted) setRos(null)
    })
    return () => controller.abort()
  }, [accessKey])

  useEffect(() => {
    const controller = new AbortController()
    const options = { signal: controller.signal }
    void Promise.allSettled([
      request<Vehicle[] | Record<string, unknown>>('/vehicles', accessKey, options).then((body) => setVehicles(arrayFrom<Vehicle>(body, 'vehicles'))),
      request<Task[] | Record<string, unknown>>('/tasks', accessKey, options).then((body) => setTasks(arrayFrom<Task>(body, 'tasks'))),
      request<Analytics>('/analytics', accessKey, options).then(setAnalytics),
    ]).then((results) => {
      if (controller.signal.aborted) return
      const failure = results.find((item) => item.status === 'rejected')
      if (failure?.status === 'rejected' && failure.reason instanceof ApiError && failure.reason.status === 401) {
        setKeyRequired(true)
      } else if (failure?.status === 'rejected') setError(errorMessage(failure.reason))
    })
    return () => controller.abort()
  }, [accessKey, latestEvent, refresh])

  async function action(callback: () => Promise<unknown>) {
    setError('')
    setBusy(true)
    try {
      await callback()
      setRefresh((previous) => previous + 1)
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) setKeyRequired(true)
      setError(errorMessage(failure))
    } finally {
      setBusy(false)
    }
  }

  async function send(text: string) {
    setSending(true)
    const id = ++dispatchSequence.current
    setError('')
    try {
      const result = await post<ChatResult>('/chat', accessKey, { text })
      setHistory((previous) => [...previous, { id, text, result }].slice(-12))
      setRefresh((previous) => previous + 1)
    } catch (failure) {
      if (failure instanceof ApiError && failure.status === 401) setKeyRequired(true)
      setHistory((previous) => previous.some((entry) => entry.id === id)
        ? previous.map((entry) => entry.id === id ? { ...entry, error: errorMessage(failure) } : entry)
        : [...previous, { id, text, error: errorMessage(failure) }].slice(-12))
    } finally {
      setSending(false)
    }
  }

  function block(cells: Cell[], blocked: boolean) {
    void action(() => post('/sim/block', accessKey, { cells, blocked }))
  }

  function saveKey(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const key = keyDraft.trim()
    if (!key) return
    sessionStorage.setItem('miracle-api-key', key)
    setSnapshot(null)
    setAccessKey(key)
    setKeyDraft('')
    setKeyRequired(false)
    setError('')
  }

  const connected = wsStatus === 'live'
  const active = snapshot?.vehicles.filter((vehicle) => ['en_route', 'to_pickup', 'to_dropoff'].includes(vehicle.status)).length ?? 0
  const displayVehicles = vehicles.map((vehicle) => ({
    ...vehicle, ...snapshot?.vehicles.find((position) => position.id === vehicle.id),
  }))
  const anomalyTarget = displayVehicles.find((vehicle) => typeof vehicle.id === 'number' && vehicle.status === 'en_route')
    ?? displayVehicles.find((vehicle) => typeof vehicle.id === 'number')
  const solver = snapshot?.solver ?? analytics?.solver
  const corridor = snapshot?.corridor_cells?.C
  const corridorBlocked = Boolean(corridor?.some(([x, y]) => snapshot?.blocked_cells.some(([bx, by]) => bx === x && by === y)))

  return (
    <>
      <header className="app-header">
        <div className="header-content">
          <a className="wordmark" href="/" aria-label="MIRACLE home"><span className="brand-mark"><Layers3 size={21} strokeWidth={1.8} /></span><span>MIRACLE</span></a>
          <span className="header-divider" /><span className="workspace-label">Warehouse operations</span>
          <div className="header-actions">
            <span className={`connection ${connected ? 'connected' : ''}`}><i />{connected ? 'Live' : wsStatus === 'connecting' ? 'Connecting' : 'Offline'}</span>
            <Button size="sm" variant="outline" disabled={keyRequired || busy || !!snapshot?.running}
              onClick={() => void action(() => post('/sim/start', accessKey))}>
              <Play size={14} />{snapshot?.running ? 'Simulation running' : 'Start simulation'}
            </Button>
          </div>
        </div>
      </header>

      <main className="workspace">
        <div className="workspace-heading"><div><h1>Warehouse fleet</h1><p>Dispatch deliveries and monitor routes in real time.</p></div>
          {solver && <span className="solver-tag"><Activity size={14} />{solver === 'cuopt' ? 'NVIDIA cuOpt' : 'Google OR-Tools'}</span>}
        </div>

        {keyRequired && <form className="auth-panel panel" onSubmit={saveKey}><label htmlFor="key"><KeyRound size={15} /> Warehouse access key</label>
          <input id="key" type="password" autoComplete="off" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} />
          <Button size="sm" type="submit" disabled={!keyDraft.trim()}>Connect <ArrowRight size={14} /></Button>
        </form>}
        {error && <div role="alert" className="error-banner"><span>{error}</span><button type="button" className="icon-button" aria-label="Dismiss error" onClick={() => setError('')}><X size={16} /></button></div>}

        <KpiBar analytics={analytics} active={active} vehicles={displayVehicles.length} />
        <div className="dashboard-grid">
          <div className="main-column">
            <ChatPanel pending={sending} disabled={keyRequired} history={history} onSend={(text) => void send(text)} />
            <WarehouseMap snapshot={snapshot} pending={busy} onBlock={block} />
            <div className="under-map">
              {corridor && <Button size="sm" variant="outline" disabled={busy} onClick={() => block(corridor, !corridorBlocked)}>
                {corridorBlocked ? <RotateCcw size={14} /> : <Ban size={14} />}{corridorBlocked ? 'Reopen corridor C' : 'Block corridor C'}
              </Button>}
              {snapshot?.events.length ? <p aria-live="polite">{snapshot.events.at(-1)?.message ?? snapshot.events.at(-1)?.kind.replaceAll('_', ' ')}</p> : null}
            </div>
          </div>
          <aside className="side-column" aria-label="Fleet and queued tasks">
            <FleetPanel vehicles={displayVehicles} canRegister={!!snapshot && !keyRequired} onRegister={() => { setSelectedVehicle(null); setRegistering(true) }}
              onSelect={(vehicle) => { setRegistering(false); setSelectedVehicle(vehicle) }} />
            {registering && <RegisterVehicle zones={snapshot?.zones ?? []} pending={busy} onClose={() => setRegistering(false)} onSave={(values) => void action(async () => {
              await post('/vehicles', accessKey, values)
              setRegistering(false)
            })} />}
            {selectedVehicle && <VehicleDetails key={selectedVehicleId} vehicle={selectedVehicle} onClose={() => setSelectedVehicle(null)}
              pending={busy} onSave={(values) => void action(async () => {
                await request(`/vehicles/${encodeURIComponent(selectedVehicle.id)}`, accessKey, { method: 'PATCH', body: JSON.stringify(values) })
                setSelectedVehicle(null)
              })} />}
            <TaskQueue tasks={tasks} pending={busy}
              onCancel={(id) => void action(() => request(`/tasks/${encodeURIComponent(id)}`, accessKey, { method: 'PATCH', body: JSON.stringify({ status: 'cancelled' }) }))}
              onPriority={(id, priority) => void action(() => request(`/tasks/${encodeURIComponent(id)}`, accessKey, { method: 'PATCH', body: JSON.stringify({ priority }) }))} />
          </aside>
        </div>

        <details className="diagnostics">
          <summary><span>Diagnostics</span><span className="diagnostic-summary"><i className={`status-dot ${telemetry.status === 'live' ? 'signal-live' : ''}`} />MQTT {telemetry.status}<ChevronDown size={16} /></span></summary>
          <div className="diagnostics-grid">
            <CVPanel accessKey={accessKey} cameraIds={cameras} detections={detections} pending={busy} onDetect={(camera, apply) => void action(async () => {
              const result = await post<{ detections: Detection[] }>('/cv/detect', accessKey, { camera_id: camera, apply })
              setDetections(result.detections)
            })} />
            <MLPanel forecast={forecast} anomalies={anomalies} ros={ros} lastEvent={telemetry.event} pending={busy} canInjectAnomaly={!!anomalyTarget}
              onForecast={() => void action(async () => setForecast(arrayFrom<ForecastPoint>(await request('/ml/forecast', accessKey), 'forecasts')))}
              onForecastDispatch={() => void action(async () => {
                await post('/ml/forecast/dispatch', accessKey, {})
                setForecast(arrayFrom<ForecastPoint>(await request('/ml/forecast', accessKey), 'forecasts'))
              })}
              onAnomalies={() => void action(async () => setAnomalies(arrayFrom<Anomaly>(await request('/ml/anomalies', accessKey), 'anomalies')))}
              onInjectAnomaly={() => anomalyTarget && void action(async () => {
                await post('/ml/anomalies', accessKey, { vehicle_id: anomalyTarget.id, speed_mps: 5, deviation_m: 18, idle_seconds: 120 })
                setAnomalies(arrayFrom<Anomaly>(await request('/ml/anomalies', accessKey), 'anomalies'))
              })}
              onRosStart={() => void action(async () => {
                try {
                  setRos(await post<RosStatus>('/ros/bridge/start', accessKey))
                } catch (failure) {
                  setRos(await request<RosStatus>('/ros/topics', accessKey))
                  throw failure
                }
              })} />
          </div>
        </details>
      </main>
    </>
  )
}

export default App
