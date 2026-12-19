import { useEffect, useMemo } from 'react'
import { CRS, latLngBounds, type LatLngBounds, type LatLngTuple } from 'leaflet'
import { CircleMarker, MapContainer, Polyline, Rectangle, Tooltip, useMap, ZoomControl } from 'react-leaflet'
import { locationLabel, type Snapshot } from './api'

const colors = {
  lane: '#a9b9aa',
  blocked: '#b6543e',
  closed: '#9b786d',
  route: '#1e6b49',
  location: '#586a5f',
  available: '#4f5b74',
}

function MapViewport({ bounds }: { bounds: LatLngBounds }) {
  const map = useMap()
  useEffect(() => {
    const fit = () => {
      map.invalidateSize({ pan: false })
      map.fitBounds(bounds, { padding: [26, 22], animate: false })
      map.setMaxBounds(bounds.pad(0.45))
    }
    fit()
    const observer = new ResizeObserver(fit)
    observer.observe(map.getContainer())
    return () => observer.disconnect()
  }, [bounds, map])
  return null
}

export default function WarehouseMap({
  snapshot,
  routeLanes,
  selectedForklift,
  pickup,
  dropoff,
  avoidedLanes,
}: {
  snapshot: Snapshot
  routeLanes: string[]
  selectedForklift: string
  pickup: string
  dropoff: string
  avoidedLanes: string[]
}) {
  const warehouse = snapshot.map
  const points = useMemo(() => Object.fromEntries(
    warehouse.waypoints.map(({ id, x_m, y_m }) => [id, [y_m, x_m] as LatLngTuple]),
  ), [warehouse.waypoints])
  const bounds = useMemo(() => {
    const viewport = latLngBounds(Object.values(points))
    for (const zone of warehouse.restricted_zones) {
      viewport.extend([zone.min_y_m, zone.min_x_m])
      viewport.extend([zone.max_y_m, zone.max_x_m])
    }
    return viewport
  }, [points, warehouse.restricted_zones])
  const closed = new Set(snapshot.blocked_lane_ids)
  const avoided = new Set(avoidedLanes)
  const laneById = new Map(warehouse.lanes.map((lane) => [lane.id, lane]))

  return (
    <div className="warehouse-map" aria-label="Interactive Warehouse A route map" role="region">
      <MapContainer
        crs={CRS.Simple}
        bounds={bounds}
        minZoom={-3}
        maxZoom={5}
        zoomSnap={0.25}
        zoomControl={false}
        attributionControl={false}
        scrollWheelZoom={false}
        style={{ width: '100%', height: '100%' }}
      >
        <MapViewport bounds={bounds} />
        <ZoomControl position="topright" />
        {warehouse.restricted_zones.map((zone) => (
          <Rectangle
            key={zone.id}
            bounds={[[zone.min_y_m, zone.min_x_m], [zone.max_y_m, zone.max_x_m]]}
            pathOptions={{ color: '#b7735e', weight: 1, fillColor: '#daa391', fillOpacity: 0.34 }}
          >
            <Tooltip>{zone.name}</Tooltip>
          </Rectangle>
        ))}
        {warehouse.lanes.map((lane) => {
          const blocked = closed.has(lane.id) || avoided.has(lane.id)
          return (
            <Polyline
              key={lane.id}
              positions={[points[lane.start], points[lane.end]]}
              pathOptions={{
                color: blocked ? colors.blocked : lane.is_open ? colors.lane : colors.closed,
                weight: blocked ? 5 : 3,
                opacity: lane.is_open || blocked ? 1 : 0.75,
                dashArray: blocked || !lane.is_open ? '6 8' : undefined,
              }}
            >
              <Tooltip sticky>{lane.id.replace(/^LANE_/, '').replaceAll('_', ' ').toLowerCase()}</Tooltip>
            </Polyline>
          )
        })}
        {routeLanes.map((id, index) => {
          const lane = laneById.get(id)
          if (!lane?.is_open || closed.has(id) || avoided.has(id)) return null
          return (
            <Polyline
              key={`${id}-${index}`}
              positions={[points[lane.start], points[lane.end]]}
              pathOptions={{ color: colors.route, weight: 5, opacity: 0.95 }}
              interactive={false}
            />
          )
        })}
        {warehouse.locations.map((location) => {
          const important = location.id === pickup || location.id === dropoff
          const label = important || location.kind === 'storage' || location.id === 'PRODUCTION_01'
          return (
            <CircleMarker
              key={location.id}
              center={points[location.waypoint_id]}
              radius={important ? 5.5 : 3.5}
              pathOptions={{
                color: important ? colors.route : colors.location,
                fillColor: 'white',
                fillOpacity: 1,
                weight: important ? 2.5 : 1.5,
              }}
            >
              <Tooltip permanent={label} direction="top" offset={[0, -5]} className="location-label">
                {locationLabel(location)}
              </Tooltip>
            </CircleMarker>
          )
        })}
        {snapshot.fleet.map((vehicle) => {
          const selected = vehicle.id === selectedForklift
          return (
            <CircleMarker
              key={vehicle.id}
              center={[vehicle.y_m, vehicle.x_m]}
              radius={selected ? 8 : 6}
              pathOptions={{ color: 'white', weight: 2, fillColor: selected ? colors.route : colors.available, fillOpacity: 1 }}
            >
              <Tooltip className="vehicle-label" direction="bottom" offset={[0, 5]} permanent>
                {vehicle.id}
              </Tooltip>
            </CircleMarker>
          )
        })}
      </MapContainer>
    </div>
  )
}
