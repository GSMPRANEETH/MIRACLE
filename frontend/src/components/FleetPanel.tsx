import { type FormEvent, useState } from 'react'
import { Plus, Truck, X } from 'lucide-react'
import type { Vehicle, Zone } from '../api'
import { finite, measure, readable } from '../lib/format'
import { Button } from './ui/button'

export function FleetPanel({ vehicles, canRegister, onRegister, onSelect }: {
  vehicles: Vehicle[]; canRegister: boolean; onRegister: () => void; onSelect: (vehicle: Vehicle) => void
}) {
  return (
    <section className="panel side-panel" aria-labelledby="fleet-heading">
      <div className="panel-heading">
        <div><h2 id="fleet-heading"><Truck size={16} /> Fleet</h2></div>
        <div className="panel-tools"><span className="counter">{vehicles.length}</span>
          <button type="button" className="icon-button" aria-label="Register forklift" disabled={!canRegister} onClick={onRegister}><Plus size={16} /></button>
        </div>
      </div>
      {vehicles.length ? <ul className="fleet-list">
        {vehicles.map((vehicle) => <li key={vehicle.id}>
          <button type="button" className="fleet-row" onClick={() => onSelect(vehicle)} aria-label={`View ${vehicle.code ?? vehicle.id} details`}>
            <span className="fleet-icon"><Truck size={15} /></span>
            <span className="row-main"><strong>{vehicle.code ?? vehicle.id}</strong><small>{measure(vehicle.capacity_kg, ' kg')}</small></span>
            <span className="fleet-battery"><small>{measure(vehicle.battery_pct, '%')}</small>{finite(vehicle.battery_pct) &&
              <progress max={100} value={vehicle.battery_pct} aria-label={`Battery for ${vehicle.code ?? vehicle.id}`} />}</span>
            <span className={`status-chip status-${vehicle.status}`}>{readable(vehicle.status)}</span>
          </button>
        </li>)}
      </ul> : <p className="panel-empty">Waiting for fleet data.</p>}
    </section>
  )
}

export function VehicleDetails({ vehicle, pending, onClose, onSave }: {
  vehicle: Vehicle; pending: boolean; onClose: () => void; onSave: (values: { battery_pct: number; status?: string }) => void
}) {
  const [battery, setBattery] = useState(String(vehicle.battery_pct ?? 100))
  const [status, setStatus] = useState(vehicle.status)
  const choices = Array.from(new Set([vehicle.status, 'idle', 'charging', 'down']))

  return <form className="panel vehicle-editor" onSubmit={(event) => { event.preventDefault(); onSave({ battery_pct: Number(battery), status: status !== vehicle.status ? status : undefined }) }}>
    <div className="vehicle-editor-heading"><strong><Truck size={15} /> {vehicle.code ?? vehicle.id}</strong>
      <button type="button" className="icon-button" onClick={onClose} aria-label="Close forklift details"><X size={16} /></button></div>
    {vehicle.ros_namespace && <small>ROS namespace · {vehicle.ros_namespace}</small>}
    {vehicle.task_id != null && <small>Task · {vehicle.task_id}</small>}
    <div className="vehicle-fields">
      <label>Battery (%)<input type="number" min={0} max={100} required value={battery} onChange={(event) => setBattery(event.target.value)} /></label>
      <label>Status<select value={status} onChange={(event) => setStatus(event.target.value)}>{choices.map((choice) => <option key={choice} value={choice}>{choice.replaceAll('_', ' ')}</option>)}</select></label>
    </div>
    <Button size="sm" type="submit" disabled={pending}>Save forklift</Button>
  </form>
}

export function RegisterVehicle({ zones, pending, onClose, onSave }: {
  zones: Zone[]; pending: boolean; onClose: () => void; onSave: (values: { code: string; capacity_kg: number; zone_id: number | null; ros_namespace: string | null }) => void
}) {
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const zone = form.get('zone')
    onSave({ code: String(form.get('code')).trim(), capacity_kg: Number(form.get('capacity')),
      zone_id: zone ? Number(zone) : null, ros_namespace: String(form.get('namespace')).trim() || null })
  }

  return <form className="panel vehicle-editor" onSubmit={submit}>
    <div className="vehicle-editor-heading"><strong><Truck size={15} /> Register forklift</strong>
      <button type="button" className="icon-button" onClick={onClose} aria-label="Close registration form"><X size={16} /></button></div>
    <div className="vehicle-fields">
      <label>Forklift code<input name="code" type="text" maxLength={40} required /></label>
      <label>Capacity (kg)<input name="capacity" type="number" min={1} required /></label>
      <label>Starting zone<select name="zone"><option value="">Automatic</option>
        {zones.filter((zone) => typeof zone.id === 'number' && zone.kind !== 'restricted' && !zone.blocked).map((zone) => <option key={zone.id} value={zone.id}>{zone.name}</option>)}
      </select></label>
      <label>ROS namespace<input name="namespace" type="text" /></label>
    </div>
    <Button size="sm" type="submit" disabled={pending}>Register</Button>
  </form>
}
