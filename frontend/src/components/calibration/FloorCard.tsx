import { Layers, Loader2 } from 'lucide-react'
import { useState } from 'react'
import { calibration } from '../../api'
import { ago } from '../../format'
import type { FloorCalibration } from '../../types'
import { GRADE_TEXT, gradeOffset } from './quality'

const SCALE_MM = 30   // bar end = this many mm off the shared floor

/** Floor levelling, like a printer's bed mesh: the plane, and how far each camera sits from it. */
export function FloorCard({ floor, cameras, busy, onDone }: {
  floor: FloorCalibration; cameras: string[]; busy: boolean; onDone: () => void
}) {
  const [working, setWorking] = useState(false)
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null)

  const run = async () => {
    setWorking(true)
    setResult(null)
    try {
      const r = await calibration.floor()
      setResult({ ok: r.success, text: r.success ? 'Saved' : r.message })
      onDone()
    } catch (e) {
      setResult({ ok: false, text: (e as Error).message })
    } finally {
      setWorking(false)
    }
  }

  return (
    <section className="card flex min-h-0 flex-col gap-4 px-5 py-4">
      <div className="flex items-center gap-3">
        <div className="grid size-9 place-items-center rounded-lg bg-accent/15 text-accent"><Layers size={18} /></div>
        <div>
          <h3 className="font-semibold">Floor</h3>
          <p className="text-xs text-muted">Levelled {ago(floor.saved_at)}</p>
        </div>
      </div>

      <dl className="grid grid-cols-[1fr_auto] gap-y-1 text-sm">
        <dt className="text-muted">Tilt</dt>
        <dd className="tabular-nums">{floor.tilt_deg != null ? `${floor.tilt_deg.toFixed(2)}°` : '–'}</dd>
        <dt className="text-muted">Height at origin</dt>
        <dd className="tabular-nums">{floor.height_mm != null ? `${floor.height_mm.toFixed(0)} mm` : '–'}</dd>
      </dl>

      <div className="flex flex-1 flex-col justify-center gap-2.5">
        <span className="text-xs text-muted">Each camera's floor against the shared floor</span>
        {cameras.map((cam) => {
          const v = floor.camera_offset_mm[cam]
          const pct = v == null ? 0 : (Math.min(Math.abs(v), SCALE_MM) / SCALE_MM) * 50
          const color = { good: 'bg-ok', fair: 'bg-warn', poor: 'bg-error', none: 'bg-idle' }[gradeOffset(v)]
          return (
            <div key={cam} className="grid grid-cols-[72px_1fr_68px] items-center gap-2 text-xs">
              <span className="text-muted">{cam}</span>
              <div className="relative h-2 rounded-full bg-line">
                <span className="absolute top-[-3px] left-1/2 h-3.5 w-px bg-muted" />
                <span className={`absolute top-0 h-full rounded-full ${color}`}
                      style={v != null && v < 0 ? { right: '50%', width: `${pct}%` } : { left: '50%', width: `${pct}%` }} />
              </div>
              <span className={`text-right tabular-nums ${GRADE_TEXT[gradeOffset(v)]}`}>
                {v == null ? '–' : `${v > 0 ? '+' : ''}${v.toFixed(1)} mm`}
              </span>
            </div>
          )
        })}
      </div>

      <button onClick={run} disabled={working || busy}
              className="pill flex cursor-pointer items-center justify-center gap-2 rounded-[calc(var(--radius)-4px)]!
                         py-2 font-medium transition hover:brightness-125 disabled:cursor-default disabled:opacity-40">
        {working && <Loader2 size={15} className="animate-spin" />}
        {working ? 'Levelling…' : 'Level floor'}
      </button>
      {result && <p className={`-mt-2 text-xs ${result.ok ? 'text-ok' : 'text-error'}`}>{result.text}</p>}
    </section>
  )
}
