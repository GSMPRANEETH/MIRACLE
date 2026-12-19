import { useEffect, useEffectEvent, useState } from 'react'
import { apiPath } from '../api'

export type Connection = 'connecting' | 'live' | 'offline'

/** JSON WebSocket against the API (e.g. /ws/sim, /ws/mqtt); reconnects with a 2 s backoff. */
export function useWebSocket<T>(path: string, key: string, onData: (data: T) => void, enabled = true) {
  const [status, setStatus] = useState<Connection>('connecting')
  const handleData = useEffectEvent(onData)

  useEffect(() => {
    if (!enabled) return
    let stopped = false
    let socket: WebSocket
    let reconnect: ReturnType<typeof setTimeout>

    function connect() {
      setStatus('connecting')
      const scheme = window.location.protocol === 'https:' ? 'wss:' : 'ws:'
      socket = new WebSocket(`${scheme}//${window.location.host}${apiPath(path, key)}`)
      socket.onopen = () => setStatus('live')
      socket.onmessage = (message) => {
        try { handleData(JSON.parse(message.data) as T) } catch { /* Wait for the next telemetry frame. */ }
      }
      socket.onclose = () => {
        if (stopped) return
        setStatus('offline')
        reconnect = setTimeout(connect, 2000)
      }
      socket.onerror = () => socket.close()
    }

    connect()
    return () => {
      stopped = true
      clearTimeout(reconnect)
      socket.close()
    }
  }, [enabled, key, path])

  return status
}
