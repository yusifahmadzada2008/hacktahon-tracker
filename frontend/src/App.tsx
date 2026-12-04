import { useEffect, useState } from 'react'
import Board from './pages/Board.tsx'
import Jury from './pages/Jury.tsx'
import Leaderboard from './pages/Leaderboard.tsx'
import Team from './pages/Team.tsx'

// Hash routes keep the build a static folder: #/ board, #/team check-in, #/jury scoring,
// #/leaderboard final standings.
export default function App() {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const onChange = () => setHash(location.hash)
    addEventListener('hashchange', onChange)
    return () => removeEventListener('hashchange', onChange)
  }, [])
  if (hash === '#/team') return <Team />
  if (hash === '#/jury') return <Jury />
  if (hash === '#/leaderboard') return <Leaderboard />
  return <Board />
}
