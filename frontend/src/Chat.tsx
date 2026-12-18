import { useEffect, useRef, useState } from 'react'
import { post } from './api'

type Msg = { role: 'user' | 'assistant'; content: string }
const SUGGESTIONS = ['Summarise the latest results', 'What are the main risks?', 'How does it compare with peers?']

/** Minimal Markdown: **bold** and blank-line paragraphs, which is all the agent contract needs for now. */
function Md({ text }: { text: string }) {
  return <>{text.split(/\n{2,}/).map((p, i) => <p key={i} className="[&:not(:first-child)]:mt-2">{p.split(/\*\*(.+?)\*\*/g).map((s, j) => (j % 2 ? <b key={j}>{s}</b> : s))}</p>)}</>
}

export function Chat({ ticker }: { ticker: string }) {
  const [byTicker, setBy] = useState<Record<string, Msg[]>>({})
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  const msgs = byTicker[ticker] ?? []
  useEffect(() => { end.current?.scrollIntoView({ behavior: 'smooth' }) }, [msgs.length, busy])

  async function send(q: string) {
    q = q.trim()
    if (!q || busy) return
    const history = msgs
    setBy((m) => ({ ...m, [ticker]: [...history, { role: 'user', content: q }] }))
    setText(''); setBusy(true)
    let answer: string
    try { answer = (await post<{ answer: string }>('/api/chat', { ticker, question: q, history })).answer }
    catch { answer = 'Sorry, I could not reach the analyst service. Check that the API is running.' }
    setBy((m) => ({ ...m, [ticker]: [...(m[ticker] ?? []), { role: 'assistant', content: answer }] }))
    setBusy(false)
  }

  return (
    <aside className="flex h-full min-h-[480px] flex-col rounded-xl border border-line bg-panel">
      <header className="flex items-center justify-between border-b border-line px-4 py-3">
        <h3 className="text-[13px] font-semibold tracking-wide">Ask the analyst</h3>
        <span className="rounded-md bg-raised px-1.5 py-0.5 text-[11px] font-medium text-muted">{ticker}</span>
      </header>
      <div className="flex-1 space-y-3 overflow-y-auto p-4">
        {!msgs.length && (
          <div className="pt-2">
            <p className="text-[13px] text-muted">Ask about {ticker}: results, risks, how it compares with peers.</p>
            <div className="mt-3 flex flex-col gap-2">
              {SUGGESTIONS.map((s) => <button key={s} onClick={() => send(s)} className="rounded-lg border border-line bg-raised/50 px-3 py-2 text-left text-[12.5px] text-muted transition-colors hover:border-accent/50 hover:text-ink">{s}</button>)}
            </div>
          </div>
        )}
        {msgs.map((m, i) => (
          <div key={i} className={`flex ${m.role === 'user' ? 'justify-end' : ''}`}>
            <div className={`max-w-[90%] rounded-2xl px-3.5 py-2.5 text-[13px] leading-relaxed ${m.role === 'user' ? 'bg-accent text-[#06101f]' : 'border border-line bg-raised text-ink'}`}><Md text={m.content} /></div>
          </div>
        ))}
        {busy && <div className="flex"><div className="rounded-2xl border border-line bg-raised px-3.5 py-2.5 text-[13px] text-faint">Thinking…</div></div>}
        <div ref={end} />
      </div>
      <form onSubmit={(e) => { e.preventDefault(); send(text) }} className="flex gap-2 border-t border-line p-3">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={`Ask about ${ticker}`}
          className="h-10 min-w-0 flex-1 rounded-lg border border-line bg-bg px-3 text-[13px] placeholder:text-faint focus:border-accent/60 focus:outline-none" />
        <button type="submit" disabled={busy || !text.trim()} className="h-10 rounded-lg bg-accent px-4 text-[13px] font-semibold text-[#06101f] transition-opacity disabled:opacity-40">Send</button>
      </form>
    </aside>
  )
}
