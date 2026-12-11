// Mirrors pallet_gateway/convert.py. Lengths in metres.

export type Status = 'ok' | 'no_pallet' | 'not_stable' | 'camera_missing' | 'unknown'

export interface Dimensions {
  stamp: number
  status: Status
  message: string
  stable: boolean
  length: number
  width: number
  height: number
  position: [number, number, number]
  orientation: [number, number, number, number] // x, y, z, w
  points: number
  captured_at?: string
}

export interface CameraHealth {
  camera: string
  level: 'ok' | 'warn' | 'error' | 'stale'
  message: string
  rate_hz: number
  age_s: string
}

export type LiveMessage =
  | { type: 'dimensions'; data: Dimensions }
  | { type: 'captured'; data: Dimensions }
  | { type: 'history'; data: Dimensions[] }
  | { type: 'health'; data: CameraHealth[] }
  | { type: 'calibration'; data: CalibrationRun }
  | { type: 'detection'; data: BoardDetection }

// ---------- calibration (pallet_gateway/calibration.py) ----------

export interface BoardDetection {
  camera: string
  corners: number
  corners_total: number
  rms_px: number
  good: boolean
  time: number
}

export interface CameraCalibration {
  camera: string
  calibrated_at: string | null
  adjusted_at: string | null                      // last fine-tune by hand
  position: [number, number, number] | null       // m, <camera>_link in world
  rpy_deg: [number, number, number] | null        // roll, pitch, yaw
  rms_px: number | null
  spread_mm: number | null
  frames: number | null
  detection: BoardDetection | null
}

export interface FloorCalibration {
  saved_at: string | null
  tilt_deg: number | null
  height_mm: number | null
  camera_offset_mm: Record<string, number>
}

export type StepState = 'pending' | 'running' | 'done' | 'failed' | 'skipped'

export interface RunStep {
  id: string
  label: string
  state: StepState
  message: string
}

export interface CalibrationRun {
  state: 'running' | 'done' | 'failed' | 'cancelled'
  started_at: number
  finished_at: number | null
  steps: RunStep[]
}

export interface CalibrationState {
  cameras: CameraCalibration[]
  floor: FloorCalibration
  sim: boolean
  board_placed: boolean | null
  run: CalibrationRun | null
}

export interface StepResult {
  success: boolean
  message: string
}
