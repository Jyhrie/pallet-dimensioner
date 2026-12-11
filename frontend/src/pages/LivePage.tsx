import { CaptureButton } from '../components/CaptureButton'
import { CloudView } from '../components/CloudView'
import { LiveDimensions } from '../components/LiveDimensions'
import { MeasurementList } from '../components/MeasurementList'
import { ReadingDetails } from '../components/ReadingDetails'
import type { Dimensions } from '../types'

export function LivePage({ live, history }: { live: Dimensions | null; history: Dimensions[] }) {
  return (
    <div className="grid min-h-0 flex-1 gap-3.5 lg:grid-cols-[340px_1fr]">
      <aside className="flex min-h-0 flex-col gap-3.5">
        <LiveDimensions live={live} />
        <MeasurementList items={history} />
        <CaptureButton live={live} />
      </aside>
      <main className="relative min-h-0">
        <CloudView live={live} />
        <ReadingDetails live={live} />
      </main>
    </div>
  )
}
