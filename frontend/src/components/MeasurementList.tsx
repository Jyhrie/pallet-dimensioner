import { clock, lwh } from '../format'
import type { Dimensions } from '../types'
import { Label } from './ui'

export function MeasurementList({ items }: { items: Dimensions[] }) {
  return (
    <section className="card flex min-h-0 flex-1 flex-col px-[18px] py-4">
      <Label>Past measurements</Label>
      {items.length === 0 && <p className="mt-2.5 text-sm text-muted">None yet</p>}
      <ol className="mt-2.5 overflow-y-auto">
        {items.map((d) => (
          <li key={d.stamp}
              className="flex justify-between border-b border-line py-2 text-sm tabular-nums last:border-0">
            <span className="text-muted">{clock(new Date(d.stamp * 1000))}</span>
            <span>{lwh(d)}</span>
          </li>
        ))}
      </ol>
    </section>
  )
}
