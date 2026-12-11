import { mm } from '../format'
import type { Dimensions } from '../types'
import { Label } from './ui'

const BADGE = {
  stable: 'bg-ok/18 text-ok',
  settling: 'bg-warn/18 text-warn',
  error: 'bg-error/18 text-error',
  idle: 'bg-idle text-muted',
}

function state(live: Dimensions | null): [keyof typeof BADGE, string] {
  if (!live) return ['idle', 'Waiting for the station']
  if (live.status === 'camera_missing') return ['error', 'Camera missing']
  if (live.status === 'no_pallet') return ['idle', 'No pallet']
  if (live.status !== 'ok') return ['error', live.status]
  return live.stable ? ['stable', 'Stable'] : ['settling', 'Settling']
}

export function LiveDimensions({ live }: { live: Dimensions | null }) {
  const [kind, label] = state(live)
  const show = live?.status === 'ok'
  return (
    <section className="card px-[18px] py-4">
      <div className="flex items-center justify-between">
        <Label>Live</Label>
        <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${BADGE[kind]}`}>{label}</span>
      </div>
      <div className="mt-3 grid gap-1">
        {(['length', 'width', 'height'] as const).map((key) => (
          <div key={key} className="grid grid-cols-[64px_1fr_auto] items-baseline">
            <span className="text-sm capitalize text-muted">{key}</span>
            <span className="text-right text-4xl font-semibold tracking-tight tabular-nums">
              {show ? mm(live[key]) : '–'}
            </span>
            <span className="ml-1.5 text-xs text-muted">mm</span>
          </div>
        ))}
      </div>
      {live?.message && <p className="mt-2.5 text-sm text-muted">{live.message}</p>}
    </section>
  )
}
