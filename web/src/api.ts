export type Delivery = {
  pickup_id: string
  dropoff_id: string
  weight_kg: number
  priority: 'low' | 'normal' | 'high'
  deadline_minutes: number | null
  min_capacity_kg: number | null
  avoid_lane_ids: string[]
}

export type WarehouseLocation = {
  id: string
  name: string
  waypoint_id: string
  kind: string
}

export type WarehouseMap = {
  warehouse_id: string
  width_m: number
  height_m: number
  waypoints: { id: string; x_m: number; y_m: number }[]
  locations: WarehouseLocation[]
  lanes: { id: string; start: string; end: string; is_open: boolean }[]
  restricted_zones: {
    id: string
    name: string
    min_x_m: number
    min_y_m: number
    max_x_m: number
    max_y_m: number
  }[]
}

export type FleetVehicle = {
  id: string
  capacity_kg: number
  battery_pct: number
  status: 'available' | 'assigned'
  x_m: number
  y_m: number
}

export type Trip = {
  id: string
  delivery: Delivery
  forklift_id: string
  status: 'to_pickup' | 'to_dropoff' | 'held' | 'completed'
  lane_ids: string[]
  remaining_m: number | null
  eta_seconds: number | null
  traveled_m: number
  loaded: boolean
  estimated_late: boolean
}

export type Snapshot = {
  map: WarehouseMap
  gemini_available: boolean
  revision: number
  blocked_lane_ids: string[]
  simulation_seconds: number
  fleet: FleetVehicle[]
  trip: Trip | null
  events: { id: string | number; kind: string; message: string }[]
}

export type Preview = {
  preview_id: string
  forklift_id: string
  lane_ids: string[]
  approach_m: number
  delivery_m: number
  distance_m: number
  eta_seconds: number
  estimated_late: boolean
}

export type ParsedDraft = {
  draft: Omit<Delivery, 'pickup_id' | 'dropoff_id' | 'weight_kg'> & {
    pickup_id: string | null
    dropoff_id: string | null
    weight_kg: number | null
  }
  issues: string[]
}

export class RequestError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
  }
}

export async function request<T>(path: string, method = 'GET', body?: unknown) {
  let response: Response
  try {
    response = await fetch(path, {
      method,
      headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store',
    })
  } catch {
    throw new RequestError('The simulator is unavailable. Try again when it reconnects.', 0)
  }
  if (!response.ok) {
    const result = await response.json().catch(() => null)
    const detail = result?.detail
    const validation = Array.isArray(detail)
      ? detail.map((issue) => issue.msg).filter(Boolean).join(' ')
      : ''
    throw new RequestError(
      typeof detail === 'string' ? detail : validation || 'The simulator could not complete this action.',
      response.status,
    )
  }
  return (await response.json()) as T
}

export const locationLabel = (location: WarehouseLocation) => {
  const conciseLabels: Record<string, string> = {
    DOCK_IN: 'Receiving',
    DOCK_OUT: 'Outbound dock',
    TRUCK_01: 'Delivery truck',
    PRODUCTION_01: 'Production',
    STAGING_01: 'Staging',
    STORAGE_A: 'Storage A',
    STORAGE_B: 'Storage B',
    STORAGE_C: 'Storage C',
  }
  return conciseLabels[location.id] ?? location.name
}
