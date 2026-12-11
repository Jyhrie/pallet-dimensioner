import { ArrowLeft, Moon, Settings, Sun } from 'lucide-react'
import { useEffect, useState } from 'react'
import { StatusBar } from './components/StatusBar'
import { CalibrationPage } from './pages/CalibrationPage'
import { LivePage } from './pages/LivePage'
import { useTheme } from './theme'
import { useLive } from './useLive'

type Page = 'live' | 'calibration'
const pageFromHash = (): Page => (location.hash === '#/calibration' ? 'calibration' : 'live')

export default function App() {
  const { connected, live, health, history, run, detections } = useLive()
  const [page, setPage] = useState<Page>(pageFromHash)
  const [theme, toggleTheme] = useTheme()

  useEffect(() => {
    const onHash = () => setPage(pageFromHash())
    window.addEventListener('hashchange', onHash)
    return () => window.removeEventListener('hashchange', onHash)
  }, [])

  const calibrating = page === 'calibration'
  return (
    <div className="flex h-screen flex-col gap-3.5 px-4 py-3.5">
      <header className="flex flex-wrap items-center gap-4">
        {calibrating && (
          <a href="#/live" title="Back to live" aria-label="Back to live"
             className="pill grid size-9 place-items-center text-muted hover:text-fg">
            <ArrowLeft size={18} />
          </a>
        )}
        <div className="flex items-center gap-2.5">
          <span className="size-[22px] rounded-md bg-accent" />
          <h1 className="font-semibold tracking-tight whitespace-nowrap">
            Pallet dimensioner
            {calibrating && <span className="font-normal text-muted"> · Calibration</span>}
          </h1>
        </div>
        <StatusBar connected={connected} cameras={health} />
        <button onClick={toggleTheme} title={theme === 'dark' ? 'Light mode' : 'Dark mode'} aria-label="Toggle theme"
                className="pill grid size-9 cursor-pointer place-items-center text-muted hover:text-fg">
          {theme === 'dark' ? <Sun size={18} /> : <Moon size={18} />}
        </button>
        <a href={calibrating ? '#/live' : '#/calibration'}
           title={calibrating ? 'Back to live' : 'Calibration'} aria-label="Calibration"
           className={`pill grid size-9 place-items-center transition ${
             calibrating ? 'bg-accent! text-on-accent' : 'text-muted hover:text-fg'}`}>
          <Settings size={18} className={calibrating ? '' : 'transition-transform hover:rotate-45'} />
        </a>
      </header>
      {/* key: the 3D views read theme colours when they mount */}
      {calibrating ? <CalibrationPage key={theme} run={run} detections={detections} />
                   : <LivePage key={theme} live={live} history={history} />}
    </div>
  )
}
