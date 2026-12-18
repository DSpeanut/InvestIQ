/** Chat client: the streamed run (server-sent events), stop, sessions, citations and feedback. */

export type ChatEvent =
  | { type: 'start'; run_id: string; thread_id: string }
  | { type: 'plan'; clarify: string | null; stages: { skill: string; ticker: string; question: string }[][] }
  | { type: 'skill_done'; skill: string; ticker: string; status: string; tools: string[]; error: string }
  | { type: 'writing' }
  | { type: 'checking'; outcome: string | null; problems: string[] }
  | { type: 'answer'; answer: string; run_id: string; thread_id: string; trace_id: string | null; outcome: string }
  | { type: 'cancelled'; answer: string; run_id: string; thread_id: string }
  | { type: 'error'; answer: string; message: string; run_id: string; thread_id: string }

export type SessionRow = { thread_id: string; ticker: string; title: string; updated_at: string; turns: number }
export type SessionDetail = { thread_id: string; ticker: string; title: string; turns: { index: number; question: string; answer: string; status: string }[] }
export type Source = { id: string; tool: string; args: Record<string, unknown>; result: unknown }

async function failure(r: Response): Promise<string> {
  const detail = await r.json().then((j) => j.detail as string, () => '')
  if (r.status === 409) return 'The previous question in this chat is still running. Wait for it, or press Stop.'
  return detail || `The analyst service answered with an error (${r.status}).`
}

/** Sends a question and calls `onEvent` for every progress event. Resolves with the final event. */
export async function streamChat(body: { ticker: string; question: string; thread_id: string | null }, onEvent: (e: ChatEvent) => void): Promise<ChatEvent> {
  const r = await fetch('/api/chat/stream', { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok || !r.body) throw new Error(await failure(r))
  const reader = r.body.getReader(), decoder = new TextDecoder()
  let buffer = '', last: ChatEvent | null = null
  for (;;) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let cut: number
    while ((cut = buffer.indexOf('\n\n')) >= 0) {
      const line = buffer.slice(0, cut).trim(); buffer = buffer.slice(cut + 2)
      if (line.startsWith('data: ')) { last = JSON.parse(line.slice(6)) as ChatEvent; onEvent(last) }
    }
  }
  if (!last || !['answer', 'cancelled', 'error'].includes(last.type)) throw new Error('The connection closed before the answer arrived.')
  return last
}

const json = (body: unknown) => ({ method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) })
export const stopRun = (runId: string) => fetch(`/api/chat/${runId}/cancel`, { method: 'POST' }).then(() => undefined, () => undefined)
export const rate = (trace_id: string, value: 'up' | 'down', thread_id: string) => fetch('/api/feedback', json({ trace_id, value, thread_id })).then((r) => r.ok, () => false)
export const listSessions = (ticker: string) => fetch(`/api/sessions?ticker=${ticker}`).then((r) => (r.ok ? (r.json() as Promise<SessionRow[]>) : []), () => [] as SessionRow[])
export const loadSession = (id: string) => fetch(`/api/sessions/${id}`).then((r) => (r.ok ? (r.json() as Promise<SessionDetail>) : null), () => null)
export const loadSource = (thread: string, id: string) => fetch(`/api/sessions/${thread}/results/${id}`).then((r) => (r.ok ? (r.json() as Promise<Source>) : null), () => null)
export const deleteSession = (id: string) => fetch(`/api/sessions/${id}`, { method: 'DELETE' }).then(() => undefined, () => undefined)

/** One progress line per event, in plain words. */
export function describe(e: ChatEvent): string | null {
  switch (e.type) {
    case 'plan':
      if (e.clarify) return 'Needs a clarification'
      return 'Plan: ' + e.stages.map((st, i) => `${e.stages.length > 1 ? `step ${i + 1}: ` : ''}${st.map((c) => c.skill.replaceAll('_', ' ') + (st.length > 1 || e.stages.length > 1 ? ` (${c.ticker})` : '')).join(' + ')}`).join(', then ')
    case 'skill_done': return `${e.skill.replaceAll('_', ' ')} ${e.status === 'ok' ? 'done' : 'failed'}${e.tools.length ? ' · ' + [...new Set(e.tools)].join(', ') : ''}`
    case 'writing': return 'Writing the answer'
    case 'checking': return e.outcome === 'passed' ? 'Checks passed' : e.outcome === 'retry' ? 'Checks found problems, rewriting' : 'Checks failed, using the safe answer'
    default: return null
  }
}
