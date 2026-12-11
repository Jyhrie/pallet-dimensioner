import { clock, yawDeg } from '../format'
import type { Dimensions } from '../types'

/** Strip over the bottom of the 3D view: where the load sits, and how fresh the reading is. */
export function ReadingDetails({ live }: { live: Dimensions | null }) {
  const ok = live?.status === 'ok'
  const items: [string, string][] = [
    ['Offset x', ok ? `${Math.round(live.position[0] * 1000)} mm` : '–'],
    ['Offset y', ok ? `${Math.round(live.position[1] * 1000)} mm` : '–'],
    ['Yaw', ok ? `${yawDeg(live.orientation).toFixed(1).replace(/^-0\.0$/, '0.0')}°` : '–'],
    ['Points', ok ? live.points.toLocaleString() : '–'],
    ['Updated', live ? clock(new Date(live.stamp * 1000)) : '–'],
  ]
  return (
    <div className="pill absolute inset-x-4 bottom-4 flex flex-wrap justify-around gap-x-8 gap-y-2 rounded-xl!
                    px-6 py-3 backdrop-blur-md">
      {items.map(([label, value]) => (
        <div key={label} className="flex items-baseline gap-2">
          <span className="text-xs text-muted">{label}</span>
          <span className="font-medium tabular-nums">{value}</span>
        </div>
      ))}
    </div>
  )
}
