import type { Analytics } from '../api'
import { finite, measure } from '../lib/format'

export function KpiBar({ analytics, active, vehicles }: { analytics: Analytics | null; active: number; vehicles: number }) {
  return (
    <section className="kpi-bar" aria-label="Fleet metrics">
      <div><span>Active forklifts</span><strong>{active}<small> / {vehicles}</small></strong></div>
      <div><span>Deliveries</span><strong>{analytics?.delivered ?? 0}</strong></div>
      <div><span>Planned distance</span><strong>{measure(analytics?.optimized_dist, ' m')}</strong>
        {finite(analytics?.naive_dist) && <small>{measure(analytics?.naive_dist, ' m')} baseline</small>}</div>
      <div><span>Distance saved</span><strong>{measure(analytics?.savings_pct, '%')}</strong></div>
      <div><span>Average ETA</span><strong>{measure(analytics?.avg_eta_seconds, ' s')}</strong></div>
      <div><span>Utilization</span><strong>{measure(analytics?.utilization, '%')}</strong></div>
    </section>
  )
}
