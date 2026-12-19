import { useEffect, useMemo, useRef, useState, type MouseEvent } from 'react'
import { Ban, Crosshair, Maximize2, RotateCcw } from 'lucide-react'
import { Button } from './ui/button'
import type { Cell, Snapshot } from '../api'

const routeColors = ['#3564ed', '#068a81', '#9462df', '#cf7b35', '#df5d88', '#47798a']
const colorFor = (index: number) => routeColors[index % routeColors.length]

type Layout = {
  width: number
  height: number
  left: number
  top: number
  unit: number
  gridHeight: number
}

const toPixel = (layout: Layout, x: number, y: number) => [
  layout.left + (x + 0.5) * layout.unit,
  layout.top + (layout.gridHeight - y - 0.5) * layout.unit,
] as const

function draw(ctx: CanvasRenderingContext2D, layout: Layout, gridWidth: number, snapshot: Snapshot | null, selected: Cell | null,
  at: (id: number | string, x: number, y: number) => Cell) {
  const { width, height, left, top, unit, gridHeight } = layout
  const boardWidth = gridWidth * unit
  const boardHeight = gridHeight * unit
  ctx.clearRect(0, 0, width, height)
  ctx.fillStyle = '#f8fafc'
  ctx.fillRect(0, 0, width, height)
  ctx.fillStyle = '#eaf0f5'
  ctx.fillRect(left, top, boardWidth, boardHeight)

  ctx.strokeStyle = '#e0e7ee'
  ctx.lineWidth = 0.6
  ctx.beginPath()
  for (let x = 0; x <= gridWidth; x += 1) {
    ctx.moveTo(left + x * unit, top)
    ctx.lineTo(left + x * unit, top + boardHeight)
  }
  for (let y = 0; y <= gridHeight; y += 1) {
    ctx.moveTo(left, top + y * unit)
    ctx.lineTo(left + boardWidth, top + y * unit)
  }
  ctx.stroke()
  ctx.strokeStyle = '#cbd7e3'
  ctx.strokeRect(left, top, boardWidth, boardHeight)
  ctx.fillStyle = '#65778b'
  ctx.font = '500 9px system-ui'
  ctx.textAlign = 'center'
  for (let x = 0; x < gridWidth; x += 5) ctx.fillText(`${x}`, toPixel(layout, x, 0)[0], top + boardHeight + 15)
  ctx.textAlign = 'right'
  for (let y = 0; y < gridHeight; y += 5) ctx.fillText(`${y}`, left - 7, toPixel(layout, 0, y)[1] + 3)

  function fillCell(x: number, y: number, fill: string, inset = 0) {
    const [cx, cy] = toPixel(layout, x, y)
    ctx.fillStyle = fill
    ctx.fillRect(cx - unit / 2 + inset, cy - unit / 2 + inset, unit - inset * 2, unit - inset * 2)
  }

  for (const [x, y] of snapshot?.walkable_cells ?? []) fillCell(x, y, '#ffffff')
  for (const zone of snapshot?.zones ?? []) {
    if (zone.kind === 'restricted') fillCell(zone.x, zone.y, '#f9e4e1')
  }
  for (const [x, y] of snapshot?.blocked_cells ?? []) {
    fillCell(x, y, '#ffe1dd', 0.7)
    const [cx, cy] = toPixel(layout, x, y)
    const radius = unit * 0.29
    ctx.strokeStyle = '#cb5348'
    ctx.lineWidth = 1
    ctx.beginPath()
    ctx.moveTo(cx - radius, cy - radius)
    ctx.lineTo(cx + radius, cy + radius)
    ctx.moveTo(cx + radius, cy - radius)
    ctx.lineTo(cx - radius, cy + radius)
    ctx.stroke()
  }

  const vehicles = snapshot?.vehicles ?? []
  for (const [index, vehicle] of vehicles.entries()) {
    if (!vehicle.path?.length) continue
    const [originX, originY] = at(vehicle.id, vehicle.x, vehicle.y)
    ctx.strokeStyle = colorFor(index)
    ctx.globalAlpha = 0.78
    ctx.lineWidth = 2.6
    ctx.lineCap = 'round'
    ctx.lineJoin = 'round'
    ctx.beginPath()
    ctx.moveTo(...toPixel(layout, originX, originY))
    for (const { x, y } of vehicle.path) ctx.lineTo(...toPixel(layout, x, y))
    ctx.stroke()
    ctx.globalAlpha = 1
  }

  ctx.textBaseline = 'middle'
  ctx.textAlign = 'center'
  ctx.font = '600 9px system-ui'
  for (const zone of snapshot?.zones ?? []) {
    const [x, y] = toPixel(layout, zone.x, zone.y)
    const color = zone.kind === 'dock' ? '#026f73' : zone.kind === 'restricted' ? '#b44c47' : '#394e65'
    ctx.fillStyle = color
    ctx.fillRect(x - 2.5, y - 2.5, 5, 5)
    const label = zone.code || zone.name
    if (unit < 9 || !label || zone.kind === 'lane') continue
    const labelWidth = ctx.measureText(label).width + 8
    ctx.fillStyle = '#f8fafc'
    ctx.fillRect(x - labelWidth / 2, y - 18, labelWidth, 13)
    ctx.fillStyle = color
    ctx.fillText(label, x, y - 11)
  }

  for (const [index, vehicle] of vehicles.entries()) {
    const [x, y] = toPixel(layout, ...at(vehicle.id, vehicle.x, vehicle.y))
    ctx.fillStyle = '#ffffff'
    ctx.beginPath()
    ctx.arc(x, y, 6.5, 0, Math.PI * 2)
    ctx.fill()
    ctx.fillStyle = vehicle.status === 'down' ? '#d9564b' : colorFor(index)
    ctx.beginPath()
    ctx.arc(x, y, 4.5, 0, Math.PI * 2)
    ctx.fill()
  }
  if (selected) {
    const [x, y] = toPixel(layout, ...selected)
    ctx.strokeStyle = '#244eca'
    ctx.lineWidth = 2
    ctx.strokeRect(x - unit / 2, y - unit / 2, unit, unit)
  }
  ctx.textBaseline = 'alphabetic'
}

export function WarehouseMap({ snapshot, pending, onBlock }: {
  snapshot: Snapshot | null
  pending: boolean
  onBlock: (cells: Cell[], blocked: boolean) => void
}) {
  const canvas = useRef<HTMLCanvasElement>(null)
  const layout = useRef<Layout | null>(null)
  const prior = useRef(new Map<number | string, Cell>())
  const [selected, setSelected] = useState<Cell | null>(null)
  const [expanded, setExpanded] = useState(false)
  const width = snapshot?.width ?? 40
  const height = snapshot?.height ?? 25
  const blockedSet = useMemo(() => new Set(snapshot?.blocked_cells?.map(([x, y]) => `${x},${y}`)), [snapshot?.blocked_cells])
  const selectedBlocked = selected !== null && blockedSet.has(selected.join(','))
  const omniverseUrl = import.meta.env.VITE_OMNIVERSE_URL as string | undefined
  const showOmniverse = snapshot?.sim === 'omniverse' && omniverseUrl

  useEffect(() => {
    const element = canvas.current
    if (!element) return
    const ctx = element.getContext('2d')
    if (!ctx) return
    let animationFrame = 0
    const previous = prior.current
    const started = performance.now()

    function render() {
      if (!element || !ctx) return
      const { width: cssWidth, height: cssHeight } = element.getBoundingClientRect()
      if (!cssWidth || !cssHeight) return
      const scale = window.devicePixelRatio || 1
      const widthPx = Math.round(cssWidth * scale)
      const heightPx = Math.round(cssHeight * scale)
      if (element.width !== widthPx || element.height !== heightPx) {
        element.width = widthPx
        element.height = heightPx
      }
      ctx.setTransform(scale, 0, 0, scale, 0, 0)
      const unit = Math.min((cssWidth - 46) / width, (cssHeight - 31) / height)
      layout.current = { width: cssWidth, height: cssHeight, left: (cssWidth - width * unit) / 2 + 3,
        top: (cssHeight - height * unit) / 2 - 5, unit, gridHeight: height }
      const progress = Math.min(1, (performance.now() - started) / 220)
      draw(ctx, layout.current, width, snapshot, selected, (id, x, y) => {
        const point = previous.get(id)
        return point ? [point[0] + (x - point[0]) * progress, point[1] + (y - point[1]) * progress] : [x, y]
      })
      if (progress < 1) animationFrame = requestAnimationFrame(render)
    }

    const observer = new ResizeObserver(() => {
      cancelAnimationFrame(animationFrame)
      render()
    })
    observer.observe(element)
    render()
    return () => {
      cancelAnimationFrame(animationFrame)
      observer.disconnect()
      prior.current = new Map(snapshot?.vehicles.map((vehicle) => [vehicle.id, [vehicle.x, vehicle.y]]))
    }
  }, [width, height, snapshot, selected, showOmniverse])

  function selectCell(event: MouseEvent<HTMLCanvasElement>) {
    if (!layout.current) return
    const { left, top, unit } = layout.current
    const bounds = event.currentTarget.getBoundingClientRect()
    const x = Math.floor((event.clientX - bounds.left - left) / unit)
    const y = height - 1 - Math.floor((event.clientY - bounds.top - top) / unit)
    if (x >= 0 && x < width && y >= 0 && y < height) setSelected([x, y])
  }

  return (
    <section className={`panel map-panel ${expanded ? 'map-expanded' : ''}`} aria-labelledby="map-heading">
      <div className="panel-heading">
        <div><h2 id="map-heading">Warehouse map</h2><p>Vehicle positions and live routes</p></div>
        <button className="icon-button" type="button" aria-label={expanded ? 'Restore map size' : 'Enlarge map'} onClick={() => setExpanded(!expanded)}>
          <Maximize2 size={16} />
        </button>
      </div>
      <div className="map-viewport">
        {showOmniverse ? <iframe src={omniverseUrl} title="Omniverse warehouse stream" allowFullScreen /> :
          <canvas ref={canvas} onClick={selectCell} aria-label="Warehouse grid with forklift positions and planned routes" />}
        {!snapshot && <span className="map-placeholder">Waiting for warehouse data</span>}
        {snapshot && <span className="map-mode"><span className="status-dot" />{showOmniverse ? '3D VIEW' : '2D VIEW'}</span>}
      </div>
      <div className="map-footer">
        <div className="map-legend" aria-label="Map legend">
          <span><i className="legend-forklift" />Forklift</span><span><i className="legend-route" />Route</span><span><i className="legend-blocked" />Blocked cell</span>
        </div>
        {selected && !showOmniverse ? <Button variant="outline" size="sm" disabled={pending} onClick={() => onBlock([selected], !selectedBlocked)}>
          {selectedBlocked ? <RotateCcw size={14} /> : <Ban size={14} />}{selectedBlocked ? 'Unblock' : 'Block'} ({selected.join(', ')})
        </Button> : <span className="map-hint"><Crosshair size={13} /> Select a cell to manage access</span>}
      </div>
    </section>
  )
}
