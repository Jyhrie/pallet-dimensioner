import type { ReactNode } from 'react'

const DOT = { ok: 'bg-ok', warn: 'bg-warn', error: 'bg-error', stale: 'bg-error', idle: 'bg-idle' }

export function Dot({ level }: { level: keyof typeof DOT }) {
  return <span className={`size-2 shrink-0 rounded-full ${DOT[level]}`} />
}

export function Label({ children }: { children: ReactNode }) {
  return <h2 className="text-[0.72rem] font-semibold uppercase tracking-[0.09em] text-muted">{children}</h2>
}
