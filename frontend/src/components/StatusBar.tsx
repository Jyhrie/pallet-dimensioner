import type { CameraHealth } from '../types'
import { Dot } from './ui'

export function StatusBar({ connected, cameras }: { connected: boolean; cameras: CameraHealth[] }) {
  return (
    <div className="ml-auto flex flex-wrap gap-1.5">
      <Chip level={connected ? 'ok' : 'error'} name={connected ? 'Server connected' : 'Server offline'} />
      {cameras.map((c) => (
        <Chip key={c.camera} level={c.level} name={c.camera}
              detail={c.level === 'ok' ? `${c.rate_hz.toFixed(1)} Hz` : c.message} />
      ))}
    </div>
  )
}

function Chip({ level, name, detail }: { level: CameraHealth['level']; name: string; detail?: string }) {
  return (
    <span className="pill inline-flex items-center gap-2 px-3 py-1 text-[0.82rem]">
      <Dot level={level} />
      {name}
      {detail && <span className="text-muted">{detail}</span>}
    </span>
  )
}
