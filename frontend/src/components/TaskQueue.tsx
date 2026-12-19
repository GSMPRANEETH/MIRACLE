import { ClipboardList, CircleDot } from 'lucide-react'
import type { Task } from '../api'
import { finite, measure, readable } from '../lib/format'

export function TaskQueue({ tasks, pending, onCancel, onPriority }: {
  tasks: Task[]; pending: boolean; onCancel: (id: Task['id']) => void; onPriority: (id: Task['id'], priority: string) => void
}) {
  return (
    <section className="panel side-panel" aria-labelledby="queue-heading">
      <div className="panel-heading"><div><h2 id="queue-heading"><ClipboardList size={16} /> Task queue</h2></div><span className="counter">{tasks.length}</span></div>
      {tasks.length ? <ul className="queue-list">
        {tasks.map((task) => <li key={task.id} className="queue-row">
          <div className="queue-line"><span className={`priority priority-${task.priority}`}><CircleDot size={10} />{readable(task.priority)}</span>
            <span className={`status-chip status-${task.status}`}>{readable(task.status)}</span></div>
          <p>{task.raw_text}</p>
          {finite(task.forecast_demand_score) && <small>Forecast score {measure(task.forecast_demand_score)}</small>}
          {['queued', 'assigned'].includes(task.status) && <div className="queue-actions">
            <button type="button" className="text-action" disabled={pending} onClick={() => onCancel(task.id)}>Cancel task</button>
            {task.status === 'queued' && <select className="compact-select" value={task.priority} disabled={pending} aria-label={`Priority of task ${task.id}`} onChange={(event) => onPriority(task.id, event.target.value)}>
              <option value="normal">Normal</option><option value="high">High</option><option value="urgent">Urgent</option>
            </select>}
          </div>}
        </li>)}
      </ul> : <p className="panel-empty">Deliveries will appear here after dispatch.</p>}
    </section>
  )
}
