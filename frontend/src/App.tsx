import { useEffect, useState, type ComponentType } from 'react'
import Board from './pages/Board.tsx'
import Jury from './pages/Jury.tsx'
import Leaderboard from './pages/Leaderboard.tsx'
import Team from './pages/Team.tsx'

// Hash routes keep the build a static folder. Projected pages keep the nav out
// of sight until someone moves the mouse or tabs into it.
const ROUTES: { hash: string; label: string; Page: ComponentType; projected?: boolean }[] = [
  { hash: '#/', label: 'Board', Page: Board, projected: true },
  { hash: '#/team', label: 'Check-in', Page: Team },
  { hash: '#/jury', label: 'Jury', Page: Jury },
  { hash: '#/leaderboard', label: 'Standings', Page: Leaderboard, projected: true },
]

const IDLE_MS = 2500

function Nav({ current, overlay }: { current: string; overlay: boolean }) {
  const [awake, setAwake] = useState(true)

  useEffect(() => {
    if (!overlay) return
    let timer = setTimeout(() => setAwake(false), IDLE_MS)
    const wake = () => {
      setAwake(true)
      clearTimeout(timer)
      timer = setTimeout(() => setAwake(false), IDLE_MS)
    }
    const events = ['pointermove', 'pointerdown', 'keydown'] as const
    events.forEach((e) => addEventListener(e, wake))
    return () => {
      clearTimeout(timer)
      events.forEach((e) => removeEventListener(e, wake))
    }
  }, [overlay])

  return (
    <nav
      className={`nav${overlay ? ' nav--overlay' : ''}${overlay && !awake ? ' nav--asleep' : ''}`}
      aria-label="Pages"
    >
      {ROUTES.map((r) => (
        <a key={r.hash} href={r.hash} aria-current={r.hash === current ? 'page' : undefined}>
          {r.label}
        </a>
      ))}
    </nav>
  )
}

export default function App() {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const onChange = () => setHash(location.hash)
    addEventListener('hashchange', onChange)
    return () => removeEventListener('hashchange', onChange)
  }, [])
  const route = ROUTES.find((r) => r.hash === hash) ?? ROUTES[0]
  return (
    <>
      <Nav key={route.hash} current={route.hash} overlay={!!route.projected} />
      <route.Page />
    </>
  )
}
