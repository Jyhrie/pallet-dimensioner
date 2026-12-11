import type { CalibrationState } from '../../types'

export type Grade = 'good' | 'fair' | 'poor' | 'none'

// what counts as a good calibration; tune here
const LIMITS = {
  rms_px: [0.5, 1.0],        // board reprojection error
  spread_mm: [5, 15],        // pose scatter over the averaged frames
  offset_mm: [8, 20],        // a camera's floor against the shared floor
  slope_deg: [0.3, 0.8],     // ... and its slope
}

function grade(value: number | null | undefined, [good, fair]: number[]): Grade {
  if (value == null || Number.isNaN(value)) return 'none'
  const v = Math.abs(value)
  return v <= good ? 'good' : v <= fair ? 'fair' : 'poor'
}

export const gradeRms = (v: number | null | undefined) => grade(v, LIMITS.rms_px)
export const gradeSpread = (v: number | null | undefined) => grade(v, LIMITS.spread_mm)
export const gradeOffset = (v: number | null | undefined) => grade(v, LIMITS.offset_mm)
export const gradeSlope = (v: number | null | undefined) => grade(v, LIMITS.slope_deg)

export const GRADE_TEXT: Record<Grade, string> = {
  good: 'text-ok', fair: 'text-warn', poor: 'text-error', none: 'text-muted',
}

const worst = (grades: Grade[]): Grade =>
  grades.includes('poor') ? 'poor' : grades.includes('fair') ? 'fair' : 'good'

/** When the camera's pose last changed: calibrated or adjusted by hand. */
export const lastChange = (c: { calibrated_at: string | null; adjusted_at: string | null }) =>
  Math.max(Date.parse(c.calibrated_at ?? '') || 0, Date.parse(c.adjusted_at ?? '') || 0)

export type Overall = 'calibrated' | 'check' | 'floor' | 'uncalibrated'

/** One verdict for the whole station, as a printer shows "calibrated" or "needs calibration". */
export function overall(s: CalibrationState): { kind: Overall; text: string; grade: Grade } {
  const missing = s.cameras.filter((c) => !c.calibrated_at)
  if (missing.length) return { kind: 'uncalibrated', text: 'Not calibrated', grade: 'poor' }
  const newestCamera = Math.max(...s.cameras.map((c) => lastChange(c)))
  if (!s.floor.saved_at || Date.parse(s.floor.saved_at) < newestCamera)
    return { kind: 'floor', text: 'Floor needs levelling', grade: 'fair' }
  const g = worst(s.cameras.flatMap((c) => [
    gradeRms(c.rms_px), gradeSpread(c.spread_mm), gradeOffset(s.floor.camera_offset_mm[c.camera]),
  ]))
  return g === 'good'
    ? { kind: 'calibrated', text: 'Calibrated', grade: 'good' }
    : { kind: 'check', text: 'Calibrated, check cameras', grade: g }
}
