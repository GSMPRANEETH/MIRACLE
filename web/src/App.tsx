import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowDownRight, ArrowRight, BatteryMedium, ChevronDown, CircleAlert, CornerDownLeft, Play, Radio, RotateCcw, Route, Sparkles, Warehouse } from 'lucide-react'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Textarea } from '@/components/ui/textarea'
import WarehouseMap from './WarehouseMap'
import { locationLabel, request, type Delivery, type ParsedDraft, type Preview, type Snapshot } from './api'

type Action = 'parse' | 'preview' | 'start' | 'lane' | 'reset'
type Connection = 'connecting' | 'live' | 'reconnecting'
type FormValues = Omit<Delivery, 'weight_kg' | 'deadline_minutes' | 'min_capacity_kg'> & {
  weight_kg: string
  deadline_minutes: string
  min_capacity_kg: string
}
type ReviewedDelivery = { delivery: Delivery; preview: Preview; closureKey: string }

const emptyForm: FormValues = {
  pickup_id: '', dropoff_id: '', weight_kg: '', priority: 'normal',
  deadline_minutes: '', min_capacity_kg: '', avoid_lane_ids: [],
}
const example = 'Move 450 kg from Receiving to Storage B within two minutes, high priority.'
const statuses = { to_pickup: 'To pickup', to_dropoff: 'Delivering', held: 'On hold', completed: 'Delivered' }
const laneControls = [
  { id: 'LANE_NORTH_WEST', label: 'Northwest aisle' },
  { id: 'LANE_EAST_CONNECTOR', label: 'East connector' },
]
const number = new Intl.NumberFormat(undefined, { maximumFractionDigits: 1 })
const meters = (distance: number | null) => distance === null ? '—' : `${number.format(distance)} m`
const seconds = (duration: number | null) => duration === null ? '—' : `${Math.ceil(duration)} s`
const friendlyLane = (id: string) => laneControls.find((lane) => lane.id === id)?.label
  ?? id.replace(/^LANE_/, '').toLowerCase().replaceAll('_', ' ')

function useSimulator() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null)
  const [connection, setConnection] = useState<Connection>('connecting')

  function acceptSnapshot(next: Snapshot, fromNewSocket = false) {
    setSnapshot((current) => {
      if (current && !fromNewSocket && next.revision < current.revision) return current
      // The map is static for the session. Keep its identity across live ticks.
      const map = current?.map.warehouse_id === next.map.warehouse_id ? current.map : next.map
      return { ...next, map }
    })
  }

  useEffect(() => {
    let stopped = false
    let reconnect: number | undefined
    let socket: WebSocket | undefined

    function connect() {
      let firstSnapshot = true
      const protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
      socket = new WebSocket(`${protocol}//${location.host}/ws`)
      socket.onmessage = ({ data }) => {
        if (stopped) return
        try {
          const next = JSON.parse(data) as Snapshot
          acceptSnapshot(next, firstSnapshot)
          firstSnapshot = false
          setConnection('live')
        } catch {
          socket?.close()
        }
      }
      socket.onclose = () => {
        if (stopped) return
        setConnection('reconnecting')
        reconnect = window.setTimeout(connect, 1500)
      }
    }

    void request<Snapshot>('/api/state').then((next) => {
      if (!stopped) setSnapshot((current) => current ?? next)
    }).catch(() => {
      if (!stopped) setConnection((current) => current === 'live' ? current : 'reconnecting')
    })
    connect()
    return () => {
      stopped = true
      window.clearTimeout(reconnect)
      socket?.close()
    }
  }, [])

  return { snapshot, connection, acceptSnapshot }
}

function App() {
  const { snapshot, connection, acceptSnapshot } = useSimulator()
  const [instruction, setInstruction] = useState('')
  const [form, setForm] = useState<FormValues>(emptyForm)
  const [review, setReview] = useState<ReviewedDelivery | null>(null)
  const [busy, setBusy] = useState<Action | null>(null)
  const [error, setError] = useState('')
  const [issues, setIssues] = useState<string[]>([])
  const actionLock = useRef(false)
  const formRevision = useRef(0)
  const reviewRef = useRef<HTMLElement>(null)
  const map = snapshot?.map
  const trip = snapshot?.trip
  const tripActive = Boolean(trip && trip.status !== 'completed')
  const closureKey = [...(snapshot?.blocked_lane_ids ?? [])].sort().join(',')
  const currentReview = review?.closureKey === closureKey && !tripActive ? review : null
  const shownTrip = currentReview ? null : trip
  const selectedDelivery = currentReview?.delivery ?? shownTrip?.delivery
  const selectedVehicle = currentReview?.preview.forklift_id ?? shownTrip?.forklift_id
  const shouldShowRoute = Boolean(selectedDelivery && selectedVehicle && snapshot)

  function changeForm(values: Partial<FormValues>) {
    formRevision.current += 1
    setForm((current) => ({ ...current, ...values }))
    setReview(null)
    setIssues([])
    setError('')
  }

  async function perform(action: Action, performAction: () => Promise<void>) {
    if (actionLock.current) return
    actionLock.current = true
    setBusy(action)
    setError('')
    try {
      await performAction()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'This action could not be completed.')
    } finally {
      actionLock.current = false
      setBusy(null)
    }
  }

  function useExample() {
    setInstruction(example)
    changeForm({ ...emptyForm, pickup_id: 'DOCK_IN', dropoff_id: 'STORAGE_B', weight_kg: '450', priority: 'high', deadline_minutes: '2' })
  }

  async function parseInstruction() {
    const originalRevision = formRevision.current
    await perform('parse', async () => {
      const result = await request<ParsedDraft>('/api/instructions/parse', 'POST', { text: instruction.trim() })
      if (originalRevision !== formRevision.current) return
      const draft = result.draft
      changeForm({
        ...draft,
        pickup_id: draft.pickup_id ?? '', dropoff_id: draft.dropoff_id ?? '',
        weight_kg: draft.weight_kg?.toString() ?? '',
        deadline_minutes: draft.deadline_minutes?.toString() ?? '',
        min_capacity_kg: draft.min_capacity_kg?.toString() ?? '',
      })
      setIssues(result.issues)
    })
  }

  async function previewDelivery(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const originalRevision = formRevision.current
    const delivery: Delivery = {
      ...form,
      weight_kg: Number(form.weight_kg),
      deadline_minutes: form.deadline_minutes === '' ? null : Number(form.deadline_minutes),
      min_capacity_kg: form.min_capacity_kg === '' ? null : Number(form.min_capacity_kg),
    }
    await perform('preview', async () => {
      setReview(null)
      const preview = await request<Preview>('/api/preview', 'POST', delivery)
      if (originalRevision !== formRevision.current) return
      setReview({ delivery, preview, closureKey })
      window.requestAnimationFrame(() => reviewRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }))
    })
  }

  async function startDelivery() {
    if (!currentReview) return
    await perform('start', async () => {
      try {
        const next = await request<Snapshot>('/api/start', 'POST', { preview_id: currentReview.preview.preview_id })
        acceptSnapshot(next)
      } finally {
        setReview(null)
      }
    })
  }

  async function toggleLane(id: string, blocked: boolean) {
    await perform('lane', async () => {
      const next = await request<Snapshot>(`/api/lanes/${id}/closure`, 'PUT', { blocked })
      acceptSnapshot(next)
      setReview(null)
    })
  }

  async function reset() {
    await perform('reset', async () => {
      const next = await request<Snapshot>('/api/reset', 'POST')
      acceptSnapshot(next)
      setInstruction('')
      changeForm(emptyForm)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    })
  }

  function nameFor(id: string) {
    const location = map?.locations.find((item) => item.id === id)
    return location ? locationLabel(location) : id
  }

  const disconnected = connection !== 'live'
  const disabled = !snapshot || Boolean(busy) || tripActive
  const routeRemaining = currentReview?.preview.distance_m ?? shownTrip?.remaining_m ?? null
  const routeEta = currentReview?.preview.eta_seconds ?? shownTrip?.eta_seconds ?? null
  const laneIds = currentReview?.preview.lane_ids ?? shownTrip?.lane_ids ?? []
  const detailCount = Number(form.priority !== 'normal') + Number(form.deadline_minutes !== '')
    + Number(form.min_capacity_kg !== '') + form.avoid_lane_ids.length

  return (
    <>
      <header className="site-header">
        <div className="header-content">
          <div className="brand">
            <span className="brand-icon"><Warehouse size={20} strokeWidth={1.7} /></span>
            <span className="brand-name">MIRACLE</span>
            <span className="header-divider" />
            <span className="brand-description">Warehouse dispatch</span>
          </div>
          <Badge variant="outline" className="connection-badge" aria-live="polite">
            <span className={`connection-dot${disconnected ? ' is-offline' : ''}`} />
            {connection === 'live' ? 'Simulator live' : connection === 'connecting' ? 'Connecting' : 'Reconnecting'}
          </Badge>
        </div>
      </header>

      <main className="page">
        <section className="intro" aria-labelledby="page-title">
          <h1 id="page-title">Plan a warehouse delivery</h1>
          <p>Choose a load, preview its route, and see how the forklift adapts when an aisle closes.</p>
        </section>

        <div className="request-card">
          <section className="instruction-section" aria-labelledby="instruction-label">
            <div className="section-title-row">
              <div className="section-heading">
                <span className="section-icon"><Sparkles size={16} /></span>
                <div>
                  <label id="instruction-label" htmlFor="instruction">Transport instruction</label>
                  <p>Describe the delivery in plain English.</p>
                </div>
              </div>
              {snapshot && <span className="gemini-status">{snapshot.gemini_available ? 'Gemini available' : 'Gemini offline'}</span>}
            </div>
            <div className="prompt-box">
              <Textarea
                id="instruction"
                value={instruction}
                onChange={(event) => setInstruction(event.target.value)}
                placeholder='Try “Move 450 kg from Receiving to Storage B”'
                maxLength={2000}
                disabled={Boolean(busy) || tripActive}
                className="prompt-input"
              />
              <div className="prompt-actions">
                <Button type="button" variant="ghost" size="sm" onClick={useExample} disabled={disabled} className="example-button">
                  <CornerDownLeft size={14} /> Try example
                </Button>
                <Button
                  type="button" size="sm" className="parse-button"
                  disabled={disabled || !snapshot?.gemini_available || !instruction.trim()}
                  onClick={() => void parseInstruction()}
                >
                  {busy === 'parse' ? 'Reading…' : 'Extract details'} <ArrowRight size={15} />
                </Button>
              </div>
            </div>
            {snapshot && !snapshot.gemini_available && (
              <p className="offline-hint">Use the delivery form below while Gemini is offline.</p>
            )}
          </section>

          <form className="delivery-form" onSubmit={(event) => void previewDelivery(event)}>
            <fieldset disabled={disabled}>
              <legend>Delivery details</legend>
              <div className="form-row">
                <label>
                  Pickup
                  <select required value={form.pickup_id} onChange={(event) => changeForm({ pickup_id: event.target.value })}>
                    <option value="">Select pickup</option>
                    {map?.locations.map((location) => <option key={location.id} value={location.id}>{locationLabel(location)}</option>)}
                  </select>
                </label>
                <label>
                  Destination
                  <select required value={form.dropoff_id} onChange={(event) => changeForm({ dropoff_id: event.target.value })}>
                    <option value="">Select destination</option>
                    {map?.locations.map((location) => <option key={location.id} value={location.id}>{locationLabel(location)}</option>)}
                  </select>
                </label>
                <label>
                  Load weight
                  <div className="input-unit"><input type="number" required min="0.01" step="any" value={form.weight_kg} onChange={(event) => changeForm({ weight_kg: event.target.value })} placeholder="500" /><span>kg</span></div>
                </label>
              </div>

              <details className="constraints">
                <summary><ChevronDown size={15} /> Delivery constraints{detailCount > 0 && <span>{detailCount} set</span>}</summary>
                <div className="form-row">
                  <label>
                    Priority
                    <select value={form.priority} onChange={(event) => changeForm({ priority: event.target.value as Delivery['priority'] })}>
                      <option value="normal">Normal</option>
                      <option value="low">Low</option>
                      <option value="high">High</option>
                    </select>
                  </label>
                  <label>
                    Deadline
                    <div className="input-unit"><input type="number" min="0.01" step="any" value={form.deadline_minutes} onChange={(event) => changeForm({ deadline_minutes: event.target.value })} placeholder="Optional" /><span>min</span></div>
                  </label>
                  <label>
                    Minimum capacity
                    <div className="input-unit"><input type="number" min="0.01" step="any" value={form.min_capacity_kg} onChange={(event) => changeForm({ min_capacity_kg: event.target.value })} placeholder="Optional" /><span>kg</span></div>
                  </label>
                </div>
                <div className="avoid-label">Avoid lanes</div>
                <div className="avoid-lanes">
                  {map?.lanes.filter((lane) => lane.is_open).map((lane) => (
                    <label key={lane.id} className="checkbox-row">
                      <input type="checkbox" checked={form.avoid_lane_ids.includes(lane.id)} onChange={(event) => {
                        changeForm({ avoid_lane_ids: event.target.checked
                          ? [...form.avoid_lane_ids, lane.id]
                          : form.avoid_lane_ids.filter((id) => id !== lane.id) })
                      }} /> {friendlyLane(lane.id)}
                    </label>
                  ))}
                </div>
              </details>
            </fieldset>

            {issues.length > 0 && (
              <ul className="draft-issues" role="status">{issues.map((issue) => <li key={issue}>{issue}</li>)}</ul>
            )}
            {(error && (!shouldShowRoute || busy === 'preview')) && (
              <p className="error-message" role="alert"><CircleAlert size={16} /> {error}</p>
            )}
            <div className="form-footer">
              <span>{tripActive ? 'A delivery is in progress.' : 'Review the forklift and route before dispatch.'}</span>
              <Button disabled={disabled} type="submit" className="primary-button">
                <Route size={16} /> {busy === 'preview' ? 'Planning…' : 'Preview route'} <ArrowRight size={15} />
              </Button>
            </div>
          </form>
        </div>

        {shouldShowRoute && selectedDelivery && selectedVehicle && snapshot && (
          <section className="review-panel" ref={reviewRef} aria-labelledby="review-heading">
            <div className="review-header">
              <div>
                <div className="review-eyebrow"><Route size={15} /> {shownTrip ? 'Delivery run' : 'Route preview'}</div>
                <h2 id="review-heading">{nameFor(selectedDelivery.pickup_id)} <ArrowRight size={22} aria-label="to" /> {nameFor(selectedDelivery.dropoff_id)}</h2>
                <p>{number.format(selectedDelivery.weight_kg)} kg <span>·</span> {selectedDelivery.priority} priority</p>
              </div>
              <div className="review-actions">
                {shownTrip && <Badge variant="secondary" className={`trip-badge trip-${shownTrip.status}`}>{statuses[shownTrip.status]}</Badge>}
                {currentReview && (
                  <Button className="primary-button" onClick={() => void startDelivery()} disabled={Boolean(busy)}>
                    <Play size={15} /> {busy === 'start' ? 'Dispatching…' : 'Start delivery'}
                  </Button>
                )}
                <Button variant="outline" onClick={() => void reset()} disabled={Boolean(busy)}><RotateCcw size={15} /> Reset demo</Button>
              </div>
            </div>

            {error && <p className="error-message" role="alert"><CircleAlert size={16} /> {error}</p>}
            {shownTrip?.status === 'held' && (
              <p className="stop-message" role="status"><CircleAlert size={16} /> Delivery is on hold. Reopen a lane to resume.</p>
            )}
            <div className="route-metrics">
              <div><span>Assigned forklift</span><strong>{selectedVehicle}</strong></div>
              <div><span>{shownTrip ? 'Distance traveled' : 'Planned distance'}</span><strong>{meters(shownTrip?.traveled_m ?? routeRemaining)}</strong></div>
              <div><span>{shownTrip ? 'Distance remaining' : 'Pickup to destination'}</span><strong>{meters(shownTrip?.remaining_m ?? currentReview?.preview.delivery_m ?? null)}</strong></div>
              <div><span>Estimated time</span><strong>{seconds(routeEta)}</strong></div>
            </div>
            {(currentReview?.preview.estimated_late || shownTrip?.estimated_late) && (
              <p className="stop-message" role="status"><CircleAlert size={16} /> This route may miss the requested deadline.</p>
            )}
            <div className="review-grid">
              <div className="map-card">
                <div className="map-header"><h3>Warehouse A</h3><span><Radio size={14} /> {shownTrip ? 'Live position' : 'Planned route'}</span></div>
                <WarehouseMap snapshot={snapshot} routeLanes={laneIds} selectedForklift={selectedVehicle} pickup={selectedDelivery.pickup_id} dropoff={selectedDelivery.dropoff_id} avoidedLanes={selectedDelivery.avoid_lane_ids} />
                <div className="map-legend"><span><i className="legend-route" /> Route</span><span><i className="legend-blocked" /> Blocked lane</span><span><i className="legend-zone" /> Restricted zone</span></div>
              </div>
              <div className="review-sidebar">
                <section className="info-card" aria-labelledby="lane-heading">
                  <h3 id="lane-heading">Aisle controls</h3>
                  <p>Close a lane to test a detour.</p>
                  {laneControls.filter(({ id }) => map?.lanes.some((lane) => lane.id === id && lane.is_open)).map(({ id, label }) => {
                    const blocked = snapshot.blocked_lane_ids.includes(id)
                    return (
                      <div className="lane-control" key={id}>
                        <span>{label}</span>
                        <Button type="button" size="sm" variant="outline" className={blocked ? 'is-blocked' : ''} onClick={() => void toggleLane(id, !blocked)} disabled={Boolean(busy)} aria-label={`${blocked ? 'Reopen' : 'Block'} ${label.toLowerCase()}`}>
                          {blocked ? 'Reopen' : 'Block'}
                        </Button>
                      </div>
                    )
                  })}
                </section>
                <section className="info-card" aria-labelledby="fleet-heading">
                  <h3 id="fleet-heading">Fleet</h3>
                  {snapshot.fleet.map((vehicle) => (
                    <div className="fleet-item" key={vehicle.id}>
                      <div><strong>{vehicle.id}</strong><span>{number.format(vehicle.capacity_kg)} kg capacity</span></div>
                      <div><Badge variant="outline" className="fleet-status">{vehicle.status}</Badge><span><BatteryMedium size={14} /> {vehicle.battery_pct}%</span></div>
                    </div>
                  ))}
                </section>
              </div>
            </div>
            {snapshot.events.length > 0 && (
              <section className="activity"><h3>Run activity</h3><ul>{snapshot.events.slice(-6).reverse().map((event) => (
                <li key={event.id}><ArrowDownRight size={14} /><span>{event.message}</span></li>
              ))}</ul></section>
            )}
          </section>
        )}

        <footer className="page-footer"><span>MIRACLE · Warehouse A</span><a href="https://ui.shadcn.com/" target="_blank" rel="noreferrer">Components from shadcn/ui</a></footer>
      </main>
    </>
  )
}

export default App
