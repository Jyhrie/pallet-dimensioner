import { useEffect, useRef, useState } from 'react'
import { wsUrl } from './api'
import type { BoardDetection, CalibrationRun, CameraHealth, Dimensions, LiveMessage } from './types'

const HISTORY = 50

/** Live station state from /ws/live, reconnecting on its own. */
export function useLive() {
  const [connected, setConnected] = useState(false)
  const [live, setLive] = useState<Dimensions | null>(null)
  const [health, setHealth] = useState<CameraHealth[]>([])
  const [history, setHistory] = useState<Dimensions[]>([])
  const [run, setRun] = useState<CalibrationRun | null>(null)
  const [detections, setDetections] = useState<Record<string, BoardDetection>>({})

  useEffect(() => {
    let ws: WebSocket
    let retry: number
    let closed = false

    const connect = () => {
      ws = new WebSocket(wsUrl('/ws/live'))
      ws.onopen = () => setConnected(true)
      ws.onclose = () => {
        setConnected(false)
        if (!closed) retry = window.setTimeout(connect, 1000)
      }
      ws.onmessage = (event) => {
        const msg = JSON.parse(event.data) as LiveMessage
        if (msg.type === 'dimensions') setLive(msg.data)
        else if (msg.type === 'health') setHealth(msg.data)
        else if (msg.type === 'history') setHistory(msg.data)
        else if (msg.type === 'captured') setHistory((h) => [msg.data, ...h].slice(0, HISTORY))
        else if (msg.type === 'calibration') setRun(msg.data)
        else if (msg.type === 'detection') setDetections((d) => ({ ...d, [msg.data.camera]: msg.data }))
      }
    }
    connect()
    return () => {
      closed = true
      window.clearTimeout(retry)
      ws.close()
    }
  }, [])

  return { connected, live, health, history, run, detections }
}

/** Latest measured point cloud from /ws/cloud (float32 x, y, z, ...). */
export function useCloud() {
  const [points, setPoints] = useState<Float32Array | null>(null)
  const ws = useRef<WebSocket | null>(null)

  useEffect(() => {
    let retry: number
    let closed = false
    const connect = () => {
      const socket = new WebSocket(wsUrl('/ws/cloud'))
      socket.binaryType = 'arraybuffer'
      socket.onmessage = (event) => setPoints(new Float32Array(event.data))
      socket.onclose = () => {
        if (!closed) retry = window.setTimeout(connect, 1000)
      }
      ws.current = socket
    }
    connect()
    return () => {
      closed = true
      window.clearTimeout(retry)
      ws.current?.close()
    }
  }, [])

  return points
}

export interface CameraCloud {
  xyz: Float32Array
  floorOffset: number | null    // m, this camera's floor above the saved floor, at the station centre
  slope: [number, number] | null   // degrees, how much steeper this camera's floor rises along x, y
}

/** Every camera's points from /ws/cameras, by camera index (for lining the cameras up). */
export function useCameraClouds(enabled = true) {
  const [clouds, setClouds] = useState<Record<number, CameraCloud>>({})

  useEffect(() => {
    if (!enabled) return
    let retry: number
    let closed = false
    let socket: WebSocket
    const connect = () => {
      socket = new WebSocket(wsUrl('/ws/cameras'))
      socket.binaryType = 'arraybuffer'
      socket.onmessage = (event) => {
        const buf = event.data as ArrayBuffer
        const view = new DataView(buf)
        const index = view.getUint32(0, true)
        const [offset, sx, sy] = [4, 8, 12].map((at) => view.getFloat32(at, true))
        const known = !Number.isNaN(offset)
        const cloud = { xyz: new Float32Array(buf, 16), floorOffset: known ? offset : null,
                        slope: known ? [sx, sy] as [number, number] : null }
        setClouds((c) => ({ ...c, [index]: cloud }))
      }
      socket.onclose = () => {
        if (!closed) retry = window.setTimeout(connect, 1000)
      }
    }
    connect()
    return () => {
      closed = true
      window.clearTimeout(retry)
      socket.close()
    }
  }, [enabled])

  return clouds
}
