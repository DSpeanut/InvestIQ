import { useEffect, useState } from 'react'

export type Period = { fy: number; fp: string }
export type Ticker = { ticker: string; name: string; sector: string | null; gics_sector: string | null }
export type Card = {
  key: string; label: string; kind: 'pct' | 'money' | 'mult'
  value: number | null; prior: number | null; change: number | null; up_is_good: boolean
  history: { label: string; value: number | null }[]
}
type N = number | null
export type Snapshot = {
  price?: N; prev_close?: N; market_cap?: N; shares_out?: N; beta?: N; high_52w?: N; low_52w?: N; avg_volume?: N
  dividend_yield?: N; pe_trailing?: N; pe_forward?: N; ps?: N; pb?: N; ev?: N; ev_ebitda?: N; peg?: N
  short_pct_float?: N; target_mean?: N; target_median?: N; target_high?: N; target_low?: N
  next_earnings_date?: string | null; day_change?: N
}
export type Company = {
  ticker: string; name: string; sector: string | null; etf: string | null
  periods: Period[]; period: Period | null; snapshot: Snapshot; cards: Card[]
  returns: Record<string, N>; quick_read: { label: string; text: string }[]
  as_of: { prices: string | null; snapshot: string | null }
}
export type Prices = {
  bars: { date: string; open: N; high: N; low: N; close: N; volume: N }[]
  rebased: { date: string; ticker: string; indexed: number }[]; etf: string | null
}
export type Market = {
  consensus: { period: string; metric: 'eps' | 'revenue'; mean: N; low: N; high: N; analysts: N; year_ago: N; growth: N }[]
  revisions: { period: string; eps_now: N; eps_30d: N; eps_90d: N; up_30d: N; down_30d: N }[]
  earnings: { quarter_end: string; eps_actual: N; eps_estimate: N; surprise_pct: N }[]
  ratings: { period: string; strong_buy: N; buy: N; hold: N; sell: N; strong_sell: N }[]
  actions: { date: string; firm: string; action: string | null; from_grade: string | null; to_grade: string | null; price_target: N; prior_price_target: N }[]
}
export type Filings = {
  events: { date: string | null; item: string; category: string; summary: string; officer: string | null; action: string | null; url: string }[]
  filings: { form: string; filing_date: string; report_date: string | null; url: string }[]
}
export type Ownership = {
  holders: { holder: string; shares: N; pct_held: N; value: N; pct_change: N; date_reported: string | null }[]
  insiders: { date: string; insider: string; position: string | null; transaction: string; shares: N; value: N; text: string }[]
  news: { published: string | null; title: string; publisher: string | null; url: string }[]
}
export type Sentiment = { available: boolean; ten_q_count: number; reason: string }

export async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
  if (!r.ok) throw new Error(`${r.status} ${r.statusText}`)
  return r.json()
}

/** GET `path` (null = do nothing). Re-fetches when the path changes; a slow old response never overwrites a newer one. */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ data: T | null; error: string | null; loading: boolean }>({ data: null, error: null, loading: !!path })
  useEffect(() => {
    if (!path) return
    const ctl = new AbortController()
    setState((s) => ({ ...s, loading: true, error: null }))
    fetch(path, { signal: ctl.signal })
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`${r.status} ${r.statusText}`))))
      .then((data: T) => setState({ data, error: null, loading: false }))
      .catch((e: Error) => { if (e.name !== 'AbortError') setState({ data: null, error: e.message, loading: false }) })
    return () => ctl.abort()
  }, [path])
  return state
}
