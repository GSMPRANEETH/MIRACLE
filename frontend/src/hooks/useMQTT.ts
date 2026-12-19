import { useEffect, useState } from 'react'
import type { FleetEvent } from '../api'
import { useWebSocket, type Connection } from './useWebSocket'

/**
 * Fleet telemetry over MQTT. Connects straight to the broker with mqtt.js when VITE_MQTT_URL is set
 * (2 s reconnect); otherwise falls back to the backend's /ws/mqtt WebSocket proxy.
 */
export function useMQTT(key: string) {
  const brokerUrl = import.meta.env.VITE_MQTT_URL as string | undefined
  const [event, setEvent] = useState<FleetEvent | null>(null)
  const [brokerStatus, setBrokerStatus] = useState<Connection>('connecting')
  const proxyStatus = useWebSocket<FleetEvent & { topic?: string }>('/ws/mqtt', key, (item) => {
    if (item && typeof item === 'object') setEvent({ ...item, kind: item.kind || item.topic || 'MQTT update' })
  }, !brokerUrl)

  useEffect(() => {
    if (!brokerUrl) return
    let stopped = false
    let close: (() => void) | undefined

    void import('mqtt').then(({ connect }) => {
      if (stopped) return
      const client = connect(brokerUrl, { reconnectPeriod: 2000 })
      close = () => { client.end(true) }
      client.on('connect', () => {
        setBrokerStatus('live')
        client.subscribe(['fleet/events', 'cv/detections', 'ml/forecasts', 'ros/bridge'])
      })
      client.on('offline', () => setBrokerStatus('offline'))
      client.on('error', () => setBrokerStatus('offline'))
      client.on('message', (topic, payload) => {
        try {
          const item = JSON.parse(payload.toString()) as FleetEvent
          setEvent({ ...item, kind: item.kind || topic })
        } catch { /* Fleet topics are JSON. */ }
      })
    }).catch(() => setBrokerStatus('offline'))

    return () => { stopped = true; close?.() }
  }, [brokerUrl])

  return { status: brokerUrl ? brokerStatus : proxyStatus, event }
}
