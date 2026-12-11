import { ago } from '../../format'
import type { CalibrationState } from '../../types'
import { Label } from '../ui'
import { GRADE_TEXT, gradeOffset, overall } from './quality'

const BADGE = { good: 'bg-ok/15 text-ok', fair: 'bg-warn/15 text-warn', poor: 'bg-error/15 text-error', none: '' }

/** The verdict at a glance: is the station fit to measure? */
export function StationStatus({ state }: { state: CalibrationState }) {
  const verdict = overall(state)
  const calibrated = state.cameras.filter((c) => c.calibrated_at)
  const newest = calibrated.map((c) => c.calibrated_at!).sort().at(-1) ?? null
  const offsets = Object.values(state.floor.camera_offset_mm)
  const worstOffset = offsets.length ? Math.max(...offsets.map(Math.abs)) : null

  return (
    <section className="card flex flex-col gap-4 px-6 py-5">
      <Label>Station</Label>
      <span className={`self-start rounded-full px-3 py-1 text-sm font-semibold ${BADGE[verdict.grade]}`}>
        {verdict.text}
      </span>
      <dl className="grid grid-cols-[1fr_auto] gap-y-2 text-sm">
        <dt className="text-muted">Cameras calibrated</dt>
        <dd className="tabular-nums">{calibrated.length} / {state.cameras.length}</dd>
        <dt className="text-muted">Last calibration</dt>
        <dd>{ago(newest)}</dd>
        <dt className="text-muted">Floor tilt</dt>
        <dd className="tabular-nums">{state.floor.tilt_deg != null ? `${state.floor.tilt_deg.toFixed(2)}°` : '–'}</dd>
        <dt className="text-muted">Cameras agree within</dt>
        <dd className={`tabular-nums ${GRADE_TEXT[gradeOffset(worstOffset)]}`}>
          {worstOffset != null ? `${worstOffset.toFixed(0)} mm` : '–'}
        </dd>
      </dl>
    </section>
  )
}
