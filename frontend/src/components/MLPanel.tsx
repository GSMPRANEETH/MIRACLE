import { useEffect, useMemo, useRef, useState } from 'react'
import { CircleGauge, Cpu, Radio } from 'lucide-react'
import { BarController, BarElement, CategoryScale, Chart, LinearScale, Tooltip } from 'chart.js'
import type { Anomaly, FleetEvent, ForecastPoint, RosStatus } from '../api'
import { measure, readable } from '../lib/format'
import { Button } from './ui/button'

Chart.register(BarController, BarElement, CategoryScale, LinearScale, Tooltip)

function DemandChart({ observations }: { observations: ForecastPoint[] }) {
  const node = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    if (!node.current || !observations.length) return
    const chart = new Chart(node.current, {
      type: 'bar',
      data: {
        labels: observations.map((point) => `${point.horizon_min} min`),
        datasets: [{ label: 'Predicted tasks', data: observations.map((point) => point.predicted_task_count),
          backgroundColor: '#5a7be4', borderRadius: 4, maxBarThickness: 40 }],
      },
      options: { responsive: true, maintainAspectRatio: false, scales: { y: { beginAtZero: true, ticks: { precision: 0 } } } },
    })
    return () => chart.destroy()
  }, [observations])
  return <div className="chart"><canvas ref={node} aria-label="Demand forecast bar chart" /></div>
}

export function MLPanel({ forecast, anomalies, ros, lastEvent, pending, canInjectAnomaly, onForecast, onForecastDispatch,
  onAnomalies, onInjectAnomaly, onRosStart }: {
  forecast: ForecastPoint[]; anomalies: Anomaly[]; ros: RosStatus | null; lastEvent: FleetEvent | null; pending: boolean
  canInjectAnomaly: boolean; onForecast: () => void; onForecastDispatch: () => void; onAnomalies: () => void
  onInjectAnomaly: () => void; onRosStart: () => void
}) {
  const [selectedZone, setSelectedZone] = useState('')
  const zones = useMemo(() => new Map(forecast.map((point) => [String(point.zone_id ?? point.zone_name ?? 'all'),
    point.zone_name ?? (point.zone_id == null ? 'All zones' : `Zone ${point.zone_id}`)])), [forecast])
  const zone = zones.has(selectedZone) ? selectedZone : zones.keys().next().value
  const observations = useMemo(() => forecast.filter((point) => String(point.zone_id ?? point.zone_name ?? 'all') === zone)
    .sort((left, right) => left.horizon_min - right.horizon_min), [forecast, zone])
  return (
    <section className="panel diagnostic-panel" aria-labelledby="signals-heading">
      <div className="panel-heading"><div><h2 id="signals-heading"><Cpu size={16} /> Fleet intelligence</h2><p>Demand forecast and anomaly checks</p></div>
        {zones.size > 1 && <select className="compact-select" aria-label="Forecast zone" value={zone ?? ''} onChange={(event) => setSelectedZone(event.target.value)}>
          {Array.from(zones, ([id, label]) => <option key={id} value={id}>{label}</option>)}
        </select>}
      </div>
      {observations.length ? <DemandChart observations={observations} /> : <p className="panel-empty diagnostics-empty"><CircleGauge size={16} /> Forecast data will appear here.</p>}
      <div className="diagnostic-actions">
        <Button size="sm" variant="outline" disabled={pending} onClick={onForecast}>Get forecast</Button>
        <Button size="sm" variant="outline" disabled={pending} onClick={onForecastDispatch}>Dispatch reposition</Button>
        <Button size="sm" variant="outline" disabled={pending} onClick={onAnomalies}>Check anomalies</Button>
        <Button size="sm" variant="outline" disabled={pending || !canInjectAnomaly} onClick={onInjectAnomaly}>Inject anomaly</Button>
      </div>
      {anomalies.length > 0 && <ul className="signal-list">{anomalies.map((item, index) => <li key={item.id ?? index}><span>{item.vehicle_code ?? item.vehicle_id} {item.message ?? item.kind ?? 'Route deviation'}</span><strong>{measure(item.score)}</strong></li>)}</ul>}
      <div className="telemetry-details"><span><Radio size={14} /> ROS bridge <small className={ros?.running ? 'ros-connected' : ''}>{ros?.running ? 'Running' : 'Offline'}</small></span>
        <Button size="sm" variant="ghost" disabled={pending || !!ros?.running} onClick={onRosStart}>Start ROS bridge</Button></div>
      {!!ros?.topics.length && <ul className="topic-list">{ros.topics.map((topic) => <li key={topic.name}>
        <code>{topic.name}</code><small>{topic.type}</small><span>{topic.direction}</span>
      </li>)}</ul>}
      {lastEvent && <p className="last-signal">Latest signal · {readable(lastEvent.kind)}</p>}
    </section>
  )
}
