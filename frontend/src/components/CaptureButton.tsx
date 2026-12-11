import { useState } from 'react'
import { sendCapture } from '../api'
import type { Dimensions } from '../types'

/** Sends the current reading; only enabled while the reading is stable. */
export function CaptureButton({ live }: { live: Dimensions | null }) {
  const [busy, setBusy] = useState(false)
  const [note, setNote] = useState('')
  const ready = live?.status === 'ok' && live.stable

  const capture = async () => {
    if (!live) return
    setBusy(true)
    try {
      await sendCapture(live)
      setNote('Captured')
    } catch (e) {
      setNote(`Failed: ${(e as Error).message}`)
    } finally {
      setBusy(false)
      window.setTimeout(() => setNote(''), 2500)
    }
  }

  return (
    <div className="flex flex-col gap-1.5">
      <button
        className="cursor-pointer rounded-[calc(var(--radius)-4px)] bg-accent p-4 text-lg font-semibold
                   text-on-accent shadow-(--shadow) transition hover:brightness-110 active:translate-y-px
                   disabled:cursor-default disabled:opacity-40 disabled:hover:brightness-100"
        disabled={!ready || busy}
        onClick={capture}
      >
        {busy ? 'Capturing…' : 'Capture'}
      </button>
      <span className="text-center text-xs text-muted">
        {note || (ready ? 'Ready' : 'Waits for a stable reading')}
      </span>
    </div>
  )
}
