import { useEffect, useMemo, useRef, useState } from 'react'
import type { Period, Ticker } from './api'
import { periodLabel } from './format'

export function Header({ tickers, ticker, onTicker, periods, period, onPeriod }: {
  tickers: Ticker[]; ticker: string; onTicker: (t: string) => void
  periods: Period[]; period: Period | null; onPeriod: (p: Period) => void
}) {
  const [q, setQ] = useState('')
  const [open, setOpen] = useState(false)
  const input = useRef<HTMLInputElement>(null)

  useEffect(() => {   // "/" jumps to search, like most dashboards
    const onKey = (e: KeyboardEvent) => {
      if (e.key === '/' && !(e.target instanceof HTMLInputElement) && !(e.target instanceof HTMLTextAreaElement)) { e.preventDefault(); input.current?.focus() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  const matches = useMemo(() => {
    const s = q.trim().toLowerCase()
    const list = s ? tickers.filter((t) => t.ticker.toLowerCase().startsWith(s) || t.name?.toLowerCase().includes(s)) : tickers
    return list.slice(0, 8)
  }, [q, tickers])

  const pick = (t: string) => { onTicker(t); setQ(''); setOpen(false); input.current?.blur() }

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-bg/85 backdrop-blur">
      <div className="mx-auto flex h-14 max-w-[1700px] items-center gap-4 px-5">
        <div className="flex items-center gap-2.5">
          <svg width="26" height="26" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="#111723" stroke="#1f293a" /><path d="M6 22l7-8 5 5 8-11" fill="none" stroke="#5b9dff" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" /></svg>
          <span className="text-[16px] font-semibold tracking-tight">invest<span className="text-accent">IQ</span></span>
        </div>

        <div className="relative ml-4 w-72">
          <input ref={input} value={q} placeholder={`Search company or ticker   (press /)`}
            onChange={(e) => { setQ(e.target.value); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setTimeout(() => setOpen(false), 120)}
            onKeyDown={(e) => { if (e.key === 'Enter' && matches[0]) pick(matches[0].ticker); if (e.key === 'Escape') { setOpen(false); input.current?.blur() } }}
            className="h-9 w-full rounded-lg border border-line bg-panel px-3 text-[13px] text-ink placeholder:text-faint focus:border-accent/60 focus:outline-none" />
          {open && matches.length > 0 && (
            <ul className="absolute left-0 right-0 top-10 overflow-hidden rounded-lg border border-line bg-raised shadow-2xl shadow-black/50">
              {matches.map((t) => (
                <li key={t.ticker}>
                  <button onMouseDown={() => pick(t.ticker)} className={`flex w-full items-center gap-3 px-3 py-2 text-left text-[13px] hover:bg-line/60 ${t.ticker === ticker ? 'text-accent' : ''}`}>
                    <span className="w-14 font-semibold">{t.ticker}</span><span className="truncate text-muted">{t.name}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="flex items-center gap-2 text-[13px] text-muted">
          <span>Period</span>
          <select value={period ? `${period.fy}|${period.fp}` : ''} disabled={!periods.length}
            onChange={(e) => { const [fy, fp] = e.target.value.split('|'); onPeriod({ fy: Number(fy), fp }) }}
            className="h-9 rounded-lg border border-line bg-panel px-2.5 text-[13px] text-ink focus:border-accent/60 focus:outline-none">
            {periods.map((p) => <option key={`${p.fy}|${p.fp}`} value={`${p.fy}|${p.fp}`}>{periodLabel(p)}</option>)}
          </select>
        </div>

        <span className="ml-auto hidden text-[12px] text-faint lg:block">Filings: SEC EDGAR · Market data: Yahoo Finance (stand-in for a licensed feed)</span>
      </div>
    </header>
  )
}
