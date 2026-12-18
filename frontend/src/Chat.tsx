import { useEffect, useRef, useState } from 'react'
import { type ChatEvent, type SessionRow, type Source, deleteSession, describe, listSessions, loadSession, loadSource, rate, stopRun, streamChat } from './chatApi'

type Msg = { role: 'user' | 'assistant'; content: string; traceId?: string | null; outcome?: string; rating?: 'up' | 'down' }
type Thread = { id: string | null; msgs: Msg[] }
const SUGGESTIONS = ['Give me a snapshot of the company', 'What are the main risks?', 'How does it compare with peers?']
const DISCLAIMER = 'Not investment advice. Answers use SEC filings and Yahoo Finance data and can be wrong; check the sources.'

function inline(s: string, key: number) {
  return s.split(/\*\*(.+?)\*\*/g).map((t, j) => (j % 2 ? <b key={`${key}-${j}`}>{t}</b> : t))
}

/** Minimal Markdown: paragraphs, bullet lists and **bold**. Citation markers like [t3] are removed here and shown as source chips. */
function Md({ text }: { text: string }) {
  const clean = text.replace(/\s?\[t\d+\]/g, '')
  return <>{clean.split(/\n{2,}/).map((block, i) => {
    const lines = block.split('\n')
    if (lines.every((l) => /^\s*[-*]\s+/.test(l))) return <ul key={i} className="ml-4 list-disc space-y-1 [&:not(:first-child)]:mt-2">{lines.map((l, j) => <li key={j}>{inline(l.replace(/^\s*[-*]\s+/, ''), j)}</li>)}</ul>
    return <p key={i} className="[&:not(:first-child)]:mt-2">{inline(block, i)}</p>
  })}</>
}

function Sources({ text, thread }: { text: string; thread: string | null }) {
  const ids = [...new Set([...text.matchAll(/\[(t\d+)\]/g)].map((m) => m[1]))]
  const [open, setOpen] = useState<Source | null>(null)
  if (!ids.length || !thread) return null
  return (
    <div className="mt-2 border-t border-line/60 pt-2">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-[11px] text-faint">Sources</span>
        {ids.map((id) => <button key={id} onClick={async () => setOpen(open?.id === id ? null : await loadSource(thread, id))}
          className={`rounded-md border px-1.5 py-0.5 text-[11px] ${open?.id === id ? 'border-accent text-ink' : 'border-line text-muted hover:border-accent/60'}`}>{id}</button>)}
      </div>
      {open && <div className="mt-2 rounded-lg border border-line bg-bg p-2 text-[11.5px]">
        <div className="mb-1 text-muted"><b className="text-ink">{open.tool}</b> {Object.entries(open.args).map(([k, v]) => `${k}=${v}`).join(', ')}</div>
        <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words text-faint">{JSON.stringify(open.result, null, 1)}</pre>
      </div>}
    </div>
  )
}

export function Chat({ ticker }: { ticker: string }) {
  const [threads, setThreads] = useState<Record<string, Thread>>({})
  const [text, setText] = useState('')
  const [steps, setSteps] = useState<string[]>([])
  const [runId, setRunId] = useState<string | null>(null)
  const [busy, setBusy] = useState<string | null>(null)       // the ticker whose question is running
  const [history, setHistory] = useState<SessionRow[] | null>(null)
  const end = useRef<HTMLDivElement>(null)
  const thread = threads[ticker] ?? { id: null, msgs: [] }
  const running = busy === ticker
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [thread.msgs.length, steps.length, running])
  useEffect(() => { setHistory(null) }, [ticker])

  const patch = (t: string, f: (th: Thread) => Thread) => setThreads((all) => ({ ...all, [t]: f(all[t] ?? { id: null, msgs: [] }) }))

  async function send(q: string) {
    q = q.trim()
    if (!q || busy) return
    const t = ticker
    patch(t, (th) => ({ ...th, msgs: [...th.msgs, { role: 'user', content: q }] }))
    setText(''); setSteps([]); setBusy(t); setHistory(null)
    const onEvent = (e: ChatEvent) => {
      if (e.type === 'start') { setRunId(e.run_id); patch(t, (th) => ({ ...th, id: e.thread_id })) }
      const line = describe(e)
      if (line) setSteps((s) => [...s, line])
    }
    try {
      const final = await streamChat({ ticker: t, question: q, thread_id: thread.id }, onEvent)
      const answer: Msg = { role: 'assistant', content: final.type === 'answer' || final.type === 'cancelled' || final.type === 'error' ? final.answer : '',
        traceId: final.type === 'answer' ? final.trace_id : null, outcome: final.type === 'answer' ? final.outcome : final.type }
      patch(t, (th) => ({ ...th, id: 'thread_id' in final && final.thread_id ? final.thread_id : th.id, msgs: [...th.msgs, answer] }))
    } catch (err) {
      patch(t, (th) => ({ ...th, msgs: [...th.msgs, { role: 'assistant', content: err instanceof Error ? err.message : 'Sorry, I could not reach the analyst service.', outcome: 'error' }] }))
    }
    setBusy(null); setRunId(null); setSteps([])
  }

  async function stop() { if (runId) await stopRun(runId) }
  function newChat() { if (!busy) { patch(ticker, () => ({ id: null, msgs: [] })); setHistory(null) } }
  async function openHistory() { setHistory(history ? null : await listSessions(ticker)) }
  async function resume(id: string) {
    const s = await loadSession(id)
    if (!s) return
    patch(ticker, () => ({ id: s.thread_id, msgs: s.turns.flatMap((x): Msg[] => [{ role: 'user', content: x.question }, { role: 'assistant', content: x.answer, outcome: x.status }]) }))
    setHistory(null)
  }
  async function thumbs(i: number, value: 'up' | 'down') {
    const m = thread.msgs[i]
    if (!m.traceId || !thread.id || m.rating) return
    patch(ticker, (th) => ({ ...th, msgs: th.msgs.map((x, j) => (j === i ? { ...x, rating: value } : x)) }))
    await rate(m.traceId, value, thread.id)
  }

  return (
    <aside className="flex h-full min-h-[480px] flex-col rounded-xl border border-line bg-panel">
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <h3 className="text-[13px] font-semibold tracking-wide">Ask the analyst</h3>
        <div className="flex items-center gap-1.5">
          <button onClick={openHistory} disabled={!!busy} className="rounded-md px-2 py-0.5 text-[11px] text-muted hover:text-ink disabled:opacity-40">History</button>
          <button onClick={newChat} disabled={!!busy || !thread.msgs.length} className="rounded-md px-2 py-0.5 text-[11px] text-muted hover:text-ink disabled:opacity-40">New chat</button>
          <span className="rounded-md bg-raised px-1.5 py-0.5 text-[11px] font-medium text-muted">{ticker}</span>
        </div>
      </header>
      {history && (
        <div className="max-h-56 overflow-y-auto border-b border-line bg-bg/60 p-2">
          {!history.length && <p className="px-2 py-1 text-[12px] text-faint">No saved chats for {ticker} yet.</p>}
          {history.map((s) => (
            <div key={s.thread_id} className="group flex items-center gap-2 rounded-md px-2 py-1.5 hover:bg-raised">
              <button onClick={() => resume(s.thread_id)} className="min-w-0 flex-1 text-left">
                <div className="truncate text-[12.5px] text-ink">{s.title || 'Untitled chat'}</div>
                <div className="text-[11px] text-faint">{s.turns} question{s.turns === 1 ? '' : 's'} · {s.updated_at.slice(0, 10)}</div>
              </button>
              <button onClick={async () => { await deleteSession(s.thread_id); setHistory(await listSessions(ticker)); if (thread.id === s.thread_id) newChat() }}
                className="text-[11px] text-faint opacity-0 hover:text-down group-hover:opacity-100">Delete</button>
            </div>
          ))}
        </div>
      )}
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {!thread.msgs.length && (
          <div className="pt-2">
            <p className="text-[13px] text-muted">Ask about {ticker}: results, risks, how it compares with peers.</p>
            <div className="mt-3 flex flex-col gap-2">
              {SUGGESTIONS.map((s) => <button key={s} onClick={() => send(s)} className="rounded-lg border border-line bg-raised/50 px-3 py-2 text-left text-[12.5px] text-muted transition-colors hover:border-accent/50 hover:text-ink">{s}</button>)}
            </div>
          </div>
        )}
        {thread.msgs.map((m, i) => (
          <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : ''}`}>
            <div className={`max-w-[92%] rounded-2xl px-3.5 py-2.5 text-[13px] leading-relaxed ${m.role === 'user' ? 'bg-accent text-[#06101f]' : 'border border-line bg-raised text-ink'}`}>
              <Md text={m.content} />
              {m.role === 'assistant' && <Sources text={m.content} thread={thread.id} />}
              {m.role === 'assistant' && m.traceId && (
                <div className="mt-2 flex gap-1.5 text-[11px] text-faint">
                  <button onClick={() => thumbs(i, 'up')} className={m.rating === 'up' ? 'text-up' : 'hover:text-ink'} aria-label="Good answer">Helpful</button>
                  <span>·</span>
                  <button onClick={() => thumbs(i, 'down')} className={m.rating === 'down' ? 'text-down' : 'hover:text-ink'} aria-label="Bad answer">Not helpful</button>
                </div>
              )}
            </div>
          </div>
        ))}
        {running && (
          <div className="flex"><div className="rounded-2xl border border-line bg-raised px-3.5 py-2.5 text-[12.5px] text-faint">
            {steps.length ? steps.map((s, i) => <div key={i} className={i === steps.length - 1 ? 'text-muted' : ''}>{s}</div>) : 'Thinking…'}
          </div></div>
        )}
        <div ref={end} />
      </div>
      <form onSubmit={(e) => { e.preventDefault(); send(text) }} className="border-t border-line p-3">
        <div className="flex gap-2">
          <input value={text} onChange={(e) => setText(e.target.value)} placeholder={`Ask about ${ticker}`} disabled={!!busy && !running}
            className="h-10 min-w-0 flex-1 rounded-lg border border-line bg-bg px-3 text-[13px] placeholder:text-faint focus:border-accent/60 focus:outline-none" />
          {running
            ? <button type="button" onClick={stop} className="h-10 rounded-lg border border-line px-4 text-[13px] font-semibold text-ink hover:border-down hover:text-down">Stop</button>
            : <button type="submit" disabled={!!busy || !text.trim()} className="h-10 rounded-lg bg-accent px-4 text-[13px] font-semibold text-[#06101f] transition-opacity disabled:opacity-40">Send</button>}
        </div>
        <p className="mt-2 text-[10.5px] leading-snug text-faint">{DISCLAIMER}</p>
      </form>
    </aside>
  )
}
