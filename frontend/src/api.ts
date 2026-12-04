// Shapes follow docs/api_and_json_data_contract.md.

export type Stages = {
  ideaDefined: boolean
  repoCreated: boolean
  firstWorkingVersion: boolean
  mainFeatureDone: boolean
  demoReady: boolean
  submitted: boolean
}

export type Commit = { hash: string; message: string; author: string; timestamp: string }

export type Team = {
  id: string
  name: string
  repoName: string
  repoUrl: string | null
  repoCreated: boolean
  language: string
  commitCount: number
  lastCommit: Commit | null
  contributors: string[]
  stages: Stages
}

export type Board = {
  event: {
    status: string
    startTime: string
    endTime: string
    serverTime: string
    isLeaderboardVisible: boolean
  }
  teams: Team[]
}

export const STAGES: [keyof Stages, string][] = [
  ['ideaDefined', 'Idea defined'],
  ['repoCreated', 'Repo created'],
  ['firstWorkingVersion', 'First working version'],
  ['mainFeatureDone', 'Main feature done'],
  ['demoReady', 'Demo ready'],
  ['submitted', 'Submitted'],
]

// Mock until the backend exists; run with VITE_MOCK=false to hit /api.
export const MOCK = import.meta.env.VITE_MOCK !== 'false'

// Mock mode replays the contract JSON as if its serverTime were page-load time,
// so the clock really runs. `?skip=40` jumps 40 minutes ahead to preview other states.
const mockLoad = Date.now()
const mockSkip = Number(new URLSearchParams(location.search).get('skip') ?? 0) * 60_000

function shiftMock(board: Board): Board {
  const delta = mockLoad - Date.parse(board.event.serverTime)
  const at = (iso: string) => new Date(Date.parse(iso) + delta).toISOString()
  return {
    event: {
      ...board.event,
      startTime: at(board.event.startTime),
      endTime: at(board.event.endTime),
      serverTime: new Date(Date.now() + mockSkip).toISOString(),
    },
    teams: board.teams.map((t) => ({
      ...t,
      stages: mockSaved(t.id) ?? t.stages,
      lastCommit: t.lastCommit && { ...t.lastCommit, timestamp: at(t.lastCommit.timestamp) },
    })),
  }
}

// Mock check-ins live in localStorage so an open board tab picks them up on its next poll.
const MOCK_PIN = '1234'
const mockKey = (teamId: string) => `mock-stages:${teamId}`

function mockSaved(teamId: string): Stages | null {
  const saved = localStorage.getItem(mockKey(teamId))
  return saved && JSON.parse(saved)
}

export async function getBoard(): Promise<Board> {
  const res = await fetch(MOCK ? '/mock/board.json' : '/api/board', { cache: 'no-store' })
  if (!res.ok) throw new Error(`Board request failed (${res.status})`)
  const board: Board = await res.json()
  return MOCK ? shiftMock(board) : board
}

export type Result = { success: boolean; message: string; status: number }

async function send(method: string, url: string, payload: unknown): Promise<Result> {
  try {
    const res = await fetch(url, {
      method,
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    })
    const body = await res.json().catch(() => ({}))
    return { success: res.ok, message: body.message ?? `Request failed (${res.status})`, status: res.status }
  } catch {
    return { success: false, message: "Can't reach the server.", status: 0 }
  }
}

export async function patchStages(teamId: string, pin: string, stages: Stages): Promise<Result> {
  if (MOCK) {
    if (pin !== MOCK_PIN) return { success: false, message: 'Invalid team PIN code.', status: 401 }
    localStorage.setItem(mockKey(teamId), JSON.stringify(stages))
    return { success: true, message: 'Team stages updated successfully.', status: 200 }
  }
  return send('PATCH', `/api/teams/${encodeURIComponent(teamId)}/stages`, { pin, stages })
}

export type JuryScore = {
  teamId: string
  juryName: string
  workingProduct: number
  creativity: number
  presentation: number
}

// Jury criteria and their maximum points, from the README rubric.
export const CRITERIA: [keyof Omit<JuryScore, 'teamId' | 'juryName'>, string, number, string][] = [
  ['workingProduct', 'Working product', 30, 'Does the app open and do what it promises?'],
  ['creativity', 'Creativity', 25, 'How original are the idea and the solution?'],
  ['presentation', 'Usability & presentation', 15, 'Interface quality and how well the demo was told.'],
]

export async function postScore(score: JuryScore): Promise<Result> {
  if (MOCK) return { success: true, message: 'Jury score recorded successfully.', status: 201 }
  return send('POST', '/api/jury/scores', score)
}

export type Ranking = {
  rank: number
  teamId: string
  teamName: string
  juryScore: number
  qualityScore: number
  processScore: number
  totalScore: number
}

export type Leaderboard = { isVisible: boolean; rankings: Ranking[] }

const MOCK_ADMIN_KEY = 'admin'

// The contract doesn't say how the admin key travels yet; we send it as the
// X-Admin-Key header. The backend must leave `rankings` empty while hidden,
// otherwise the lock is only cosmetic. The mock behaves that way.
export async function getLeaderboard(adminKey = ''): Promise<{ status: number; data: Leaderboard | null }> {
  if (MOCK) {
    const data: Leaderboard = await (await fetch('/mock/leaderboard.json', { cache: 'no-store' })).json()
    if (data.isVisible || adminKey === MOCK_ADMIN_KEY) return { status: 200, data: { ...data, isVisible: true } }
    return { status: adminKey ? 401 : 200, data: { isVisible: false, rankings: [] } }
  }
  const res = await fetch('/api/leaderboard', {
    cache: 'no-store',
    headers: adminKey ? { 'X-Admin-Key': adminKey } : {},
  })
  return { status: res.status, data: res.ok ? await res.json() : null }
}
