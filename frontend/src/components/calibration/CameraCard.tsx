import { Camera, Loader2, SlidersHorizontal } from 'lucide-react'
import { useState } from 'react'
import { calibration } from '../../api'
import { ago } from '../../format'
import type { BoardDetection, CameraCalibration } from '../../types'
import { Dot } from '../ui'
import { GRADE_TEXT, gradeOffset, gradeRms, gradeSpread, type Grade } from './quality'

/** Manual calibration of one camera: live IR view with the board drawn, last result, Calibrate. */
export function CameraCard({ cam, detection, offsetMm, busy, onDone, onAdjust }: {
  cam: CameraCalibration
  detection: BoardDetection | undefined
  offsetMm: number | undefined
  busy: boolean               // the auto run is using the cameras
  onDone: () => void
  onAdjust: () => void
}) {
  const [working, setWorking] = useState(false)
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null)
  const seen = detection && Date.now() / 1000 - detection.time < 2 ? detection : undefined

  const run = async () => {
    setWorking(true)
    setResult(null)
    try {
      const r = await calibration.camera(cam.camera)
      setResult({ ok: r.success, text: r.success ? 'Saved' : r.message })
      onDone()
    } catch (e) {
      setResult({ ok: false, text: (e as Error).message })
    } finally {
      setWorking(false)
    }
  }

  return (
    <section className="card flex min-h-0 flex-col overflow-hidden">
      <div className="relative min-h-0 flex-1 bg-black">
        <img src={calibration.previewUrl(cam.camera)} alt={`${cam.camera} IR view`}
             className="absolute inset-0 size-full object-contain" />
        <div className="absolute inset-x-3 top-3 flex items-center justify-between gap-2">
          <span className="flex items-center gap-1.5 rounded-full bg-black/60 px-2.5 py-1 text-xs font-medium text-white backdrop-blur">
            <Camera size={13} /> {cam.camera}
          </span>
          <span className="flex items-center gap-1.5 rounded-full bg-black/60 px-2.5 py-1 text-xs text-white backdrop-blur">
            <Dot level={!seen ? 'idle' : seen.good ? 'ok' : 'warn'} />
            {!seen ? 'No board' : `${seen.corners}/${seen.corners_total} corners${seen.rms_px ? ` · ${seen.rms_px.toFixed(2)} px` : ''}`}
          </span>
        </div>
      </div>

      <div className="flex flex-col gap-3 px-4 py-3.5">
        <dl className="grid grid-cols-[1fr_auto] gap-y-1 text-sm">
          <dt className="text-muted">Calibrated</dt>
          <dd>{ago(cam.calibrated_at)}{cam.adjusted_at && <span className="text-muted"> · adjusted</span>}</dd>
          <Row label="Board error" value={cam.rms_px} unit=" px" digits={2} grade={gradeRms(cam.rms_px)} />
          <Row label="Pose spread" value={cam.spread_mm} unit=" mm" digits={1} grade={gradeSpread(cam.spread_mm)} />
          <Row label="Floor offset" value={offsetMm} unit=" mm" digits={1} grade={gradeOffset(offsetMm)} signed />
        </dl>
        <div className="grid grid-cols-[1fr_auto] gap-2">
          <button onClick={run} disabled={working || busy || !seen?.good}
                  title={!seen?.good ? 'The board must be in view' : undefined}
                  className="pill flex cursor-pointer items-center justify-center gap-2 rounded-[calc(var(--radius)-4px)]!
                             py-2 font-medium transition hover:brightness-125 disabled:cursor-default disabled:opacity-40">
            {working && <Loader2 size={15} className="animate-spin" />}
            {working ? 'Calibrating…' : 'Calibrate'}
          </button>
          <button onClick={onAdjust} disabled={busy || !cam.calibrated_at} title="Fine-tune x, y, z, roll, pitch, yaw"
                  className="pill flex cursor-pointer items-center gap-2 rounded-[calc(var(--radius)-4px)]! px-3.5
                             font-medium transition hover:brightness-125 disabled:cursor-default disabled:opacity-40">
            <SlidersHorizontal size={15} /> Adjust
          </button>
        </div>
        {result && <p className={`-mt-1 text-xs ${result.ok ? 'text-ok' : 'text-error'}`}>{result.text}</p>}
      </div>
    </section>
  )
}

function Row({ label, value, unit, digits, grade, signed }: {
  label: string; value: number | null | undefined; unit: string; digits: number; grade: Grade; signed?: boolean
}) {
  const text = value == null ? '–' : `${signed && value > 0 ? '+' : ''}${value.toFixed(digits)}${unit}`
  return (
    <>
      <dt className="text-muted">{label}</dt>
      <dd className={`tabular-nums ${GRADE_TEXT[grade]}`}>{text}</dd>
    </>
  )
}
