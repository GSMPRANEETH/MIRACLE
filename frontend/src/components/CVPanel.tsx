import { useState } from 'react'
import { Camera, VideoOff } from 'lucide-react'
import { apiPath, type Detection } from '../api'
import { measure } from '../lib/format'
import { Button } from './ui/button'

export function CVPanel({ accessKey, detections, pending, onDetect, cameraIds }: {
  accessKey: string; detections: Detection[]; pending: boolean; onDetect: (id: string, apply: boolean) => void; cameraIds: string[]
}) {
  const [selectedCamera, setSelectedCamera] = useState('')
  const camera = cameraIds.includes(selectedCamera) ? selectedCamera : cameraIds[0]
  const [feed, setFeed] = useState(false)
  const [feedError, setFeedError] = useState(false)
  const visibleDetections = detections.filter((item) => !item.camera_id || item.camera_id === camera)

  return (
    <section className="panel diagnostic-panel" aria-labelledby="camera-heading">
      <div className="panel-heading"><div><h2 id="camera-heading"><Camera size={16} /> Obstacle detection</h2><p>Simulated camera feed</p></div>
        <select aria-label="Camera" className="compact-select" value={camera ?? ''} disabled={!camera} onChange={(event) => { setSelectedCamera(event.target.value); setFeedError(false) }}>
          {cameraIds.map((id, index) => <option key={id} value={id}>Camera {index + 1}</option>)}
        </select>
      </div>
      {feed && camera ? <div className="camera-preview">
        {feedError ? <span>Camera feed unavailable.</span> : <img src={apiPath(`/cv/feed/${encodeURIComponent(camera)}`, accessKey)} alt={`Live simulated feed from ${camera}`} onError={() => setFeedError(true)} />}
        {!feedError && visibleDetections.map((item, index) => item.bbox && <span className="detection-box" key={`${item.obstacle_type}-${index}`}
          style={{ left: `${item.bbox[0] * 100}%`, top: `${item.bbox[1] * 100}%`, width: `${item.bbox[2] * 100}%`, height: `${item.bbox[3] * 100}%` }} />)}
      </div> : <div className="camera-preview"><VideoOff size={16} /><span>Camera preview off</span></div>}
      <div className="diagnostic-actions">
        <Button size="sm" variant="outline" disabled={!camera} onClick={() => { setFeed(!feed); setFeedError(false) }}>{feed ? 'Hide camera' : 'Show camera'}</Button>
        <Button size="sm" variant="outline" disabled={!camera || pending} onClick={() => onDetect(camera, false)}>Detect obstacles</Button>
        <Button size="sm" variant="outline" disabled={!camera || pending || !visibleDetections.length} onClick={() => onDetect(camera, true)}>Block detected cells</Button>
      </div>
      {visibleDetections.length > 0 && <ul className="signal-list">{visibleDetections.map((item, index) => <li key={index}><span>{item.obstacle_type}{item.zone_name ? ` · ${item.zone_name}` : ''}</span><strong>{measure(item.confidence * 100, '%')}</strong></li>)}</ul>}
    </section>
  )
}
