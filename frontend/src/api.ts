import type { CalibrationState, Dimensions, StepResult } from './types'

/** A camera pose as the adjust view edits it: metres and degrees. */
export interface Pose { x: number; y: number; z: number; roll: number; pitch: number; yaw: number }

/**
 * Capture button: hand the current reading to the server.
 * TODO: left blank on purpose; the backend will send the data out.
 */
export async function sendCapture(reading: Dimensions): Promise<void> {
  void reading
}

export const wsUrl = (path: string) =>
  `${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}${path}`

async function request<T>(method: 'GET' | 'POST', path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!res.ok) throw new Error((await res.json().catch(() => null))?.detail ?? res.statusText)
  return res.json() as Promise<T>
}

// ---------- calibration ----------
export const calibration = {
  state: () => request<CalibrationState>('GET', '/api/calibration'),
  startAuto: (cameras: boolean, floor: boolean) => request('POST', '/api/calibration/auto', { cameras, floor }),
  cancelAuto: () => request('POST', '/api/calibration/auto/cancel'),
  camera: (cam: string) => request<StepResult>('POST', `/api/calibration/cameras/${cam}`),
  floor: () => request<StepResult>('POST', '/api/calibration/floor'),
  pose: (cam: string, p: Pose, save: boolean) =>
    request<StepResult>('POST', `/api/calibration/cameras/${cam}/pose`, { ...p, save }),
  placeBoard: (placed: boolean) => request('POST', '/api/calibration/board', { placed }),
  previewUrl: (cam: string) => `/api/calibration/cameras/${cam}/preview`,
}
