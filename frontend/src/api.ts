export type Cell = [number, number]

export type Zone = {
  id: number | string
  code?: string
  name: string
  x: number
  y: number
  z?: number
  kind: string
  blocked?: boolean
}

export type Vehicle = {
  id: number | string
  code?: string
  capacity_kg?: number
  battery_pct?: number
  status: string
  ros_namespace?: string
  task_id?: number | string | null
}

export type VehiclePosition = Vehicle & {
  x: number
  y: number
  z?: number
  path?: { x: number; y: number; z?: number; t?: number }[]
}

export type FleetEvent = {
  id?: number | string
  ts?: string
  kind: string
  message?: string
  payload?: Record<string, unknown>
}

export type Snapshot = {
  t: number
  width: number
  height: number
  running: boolean
  sim: 'canvas' | 'omniverse'
  solver: 'ortools' | 'cuopt'
  vehicles: VehiclePosition[]
  zones: Zone[]
  walkable_cells: Cell[]
  blocked_cells: Cell[]
  corridor_cells?: Record<string, Cell[]>
  events: FleetEvent[]
}

export type Task = {
  id: number | string
  raw_text: string
  priority: string
  status: string
  weight_kg?: number
  pickup?: string
  dropoff?: string
  forecast_demand_score?: number | null
}

export type ChatResult = {
  task: Task | null
  allocation: {
    vehicle_code?: string
    code?: string
    vehicle_id?: number | string
    /** Travel distance from the chosen forklift to the pickup, in metres. */
    distance_m?: number
    /** Human-readable scorer explanation, e.g. "FLT-03 (1000 kg, 87% battery, 12 m away): closest capable forklift". */
    reason?: string
  } | null
  plan: { total_dist?: number; total_distance_m?: number; solver?: string } | null
  warnings: string[]
}

export type Analytics = {
  naive_dist: number | null
  optimized_dist: number | null
  savings_pct: number | null
  utilization: number | null
  solver: string
  delivered: number
  avg_eta_seconds: number | null
}

export type Detection = {
  camera_id?: string
  obstacle_type: string
  zone_name?: string
  confidence: number
  bbox?: [number, number, number, number]
}

export type ForecastPoint = { zone_id?: number | string; zone_name?: string; horizon_min: number; predicted_task_count: number }
export type Anomaly = { id?: string | number; vehicle_code?: string; vehicle_id?: string | number; kind?: string; message?: string; score?: number }

export type RosStatus = {
  running: boolean
  topics: { name: string; type: string; direction: string }[]
}

export class ApiError extends Error {
  status: number

  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export function apiPath(path: string, key: string) {
  if (!key) return path
  const separator = path.includes('?') ? '&' : '?'
  return `${path}${separator}${new URLSearchParams({ key })}`
}

export async function request<T>(path: string, key: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (key) headers.set('X-API-Key', key)
  if (init.body) headers.set('Content-Type', 'application/json')
  const response = await fetch(path, { ...init, headers })
  const body = response.headers.get('content-type')?.includes('application/json') ? await response.json() : null
  if (!response.ok) {
    const details = body?.detail
    const message = typeof details === 'string' ? details : Array.isArray(details)
      ? details.map((detail) => detail.msg).filter(Boolean).join(', ')
      : `Request failed (${response.status}).`
    throw new ApiError(response.status, message)
  }
  return body as T
}

export function arrayFrom<T>(body: T[] | Record<string, unknown>, key: string): T[] {
  if (Array.isArray(body)) return body
  const entries = body?.[key]
  return Array.isArray(entries) ? entries as T[] : []
}

export const post = <T,>(path: string, key: string, body?: unknown) => request<T>(path, key, {
  method: 'POST',
  body: body === undefined ? undefined : JSON.stringify(body),
})
