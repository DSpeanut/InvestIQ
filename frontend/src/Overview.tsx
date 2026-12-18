import { useMemo } from 'react'
import type { Card, Company, Sentiment } from './api'
import { useApi } from './api'
import { Chart, C } from './Chart'
import type { Option } from './Chart'
import * as f from './format'
import { Panel, Pill, Skeleton } from './ui'

function fmtValue(c: Card) { return c.kind === 'pct' ? f.pct(c.value) : c.kind === 'money' ? f.money(c.value) : f.num(c.value) }
function fmtChange(c: Card) {
  if (c.change == null) return null
  return c.kind === 'pct' ? f.pp(c.change) : c.kind === 'money' ? f.pct(c.change, 1, true) : `${c.change > 0 ? '+' : ''}${c.change.toFixed(2)}x`
}

function Spark({ points, up }: { points: (number | null)[]; up: boolean }) {
  const option = useMemo<Option>(() => {
    const colour = up ? C.up : C.down
    return {
      animation: false, tooltip: { show: false }, grid: { left: 2, right: 2, top: 4, bottom: 2 },
      xAxis: { type: 'category', show: false, data: points.map((_, i) => i) }, yAxis: { type: 'value', show: false, scale: true },
      series: [{ type: 'line', data: points, smooth: true, showSymbol: false, lineStyle: { width: 1.8, color: colour },
        areaStyle: { color: { type: 'linear', x: 0, y: 0, x2: 0, y2: 1, colorStops: [{ offset: 0, color: colour + '40' }, { offset: 1, color: colour + '00' }] } } }],
    }
  }, [points, up])
  return <Chart option={option} height={38} />
}

function MetricCard({ c }: { c: Card }) {
  const change = fmtChange(c)
  const good = c.change != null && c.change * (c.up_is_good ? 1 : -1) > 0
  const flat = c.change != null && Math.abs(c.change) < 1e-9
  const points = c.history.map((h) => h.value)
  return (
    <div className="rounded-xl border border-line bg-panel p-4" title={c.value == null ? 'This company does not report the inputs for this metric (common for banks).' : undefined}>
      <div className="text-[11px] font-medium uppercase tracking-wider text-faint">{c.label}</div>
      <div className="num mt-1.5 text-[26px] font-semibold leading-none tracking-tight">{fmtValue(c)}</div>
      <div className="mt-2 flex h-5 items-center gap-1.5">
        {change && <Pill tone={flat ? 'neutral' : good ? 'up' : 'down'}>{change}</Pill>}
        {change && <span className="text-[11px] text-faint">vs prior year</span>}
      </div>
      <div className="mt-2 h-[38px]">{points.filter((p) => p != null).length > 1 ? <Spark points={points} up={good || flat || c.change == null} /> : null}</div>
    </div>
  )
}

export function Metrics({ company }: { company: Company }) {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-3">
      {company.cards.map((c) => <MetricCard key={c.key} c={c} />)}
      {!company.cards.length && <p className="col-span-full text-sm text-faint">No computed metrics for this company.</p>}
    </div>
  )
}

export function CompanyStrip({ company }: { company: Company }) {
  const s = company.snapshot
  const range = s.high_52w != null && s.low_52w != null && s.price != null && s.high_52w > s.low_52w
    ? Math.min(100, Math.max(0, ((s.price - s.low_52w) / (s.high_52w - s.low_52w)) * 100)) : null
  const dc = s.day_change
  return (
    <div className="rounded-xl border border-line bg-gradient-to-br from-panel to-[#0e1520] p-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-2xl font-semibold tracking-tight">{company.name}</h1>
            <Pill tone="accent">{company.ticker}</Pill>{company.sector && <Pill>{company.sector}</Pill>}
          </div>
          <p className="mt-1 text-[12px] text-faint">Prices as of {f.day(company.as_of.prices)}</p>
        </div>
        <div className="flex items-baseline gap-3">
          <span className="num text-4xl font-semibold tracking-tight">{f.price(s.price)}</span>
          {dc != null && <Pill tone={dc >= 0 ? 'up' : 'down'}>{dc >= 0 ? '▲' : '▼'} {f.pct(Math.abs(dc), 2)}</Pill>}
        </div>
      </div>
      <dl className="mt-5 grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-5">
        {[['Market cap', f.money(s.market_cap)], ['P/E (forward)', f.mult(s.pe_forward)], ['EV / EBITDA', f.mult(s.ev_ebitda)],
          ['Next earnings', s.next_earnings_date ? f.day(s.next_earnings_date) : f.DASH]].map(([k, v]) => (
          <div key={k}><dt className="text-[11px] uppercase tracking-wider text-faint">{k}</dt><dd className="num mt-1 text-[15px] font-medium">{v}</dd></div>
        ))}
        <div>
          <dt className="text-[11px] uppercase tracking-wider text-faint">52-week range</dt>
          <dd className="num mt-1 text-[13px] text-muted">{f.num(s.low_52w, 0)} – {f.num(s.high_52w, 0)}</dd>
          {range != null && <div className="relative mt-1.5 h-1.5 rounded-full bg-line"><div className="absolute top-1/2 h-3 w-1 -translate-y-1/2 rounded bg-accent" style={{ left: `calc(${range}% - 2px)` }} /></div>}
        </div>
      </dl>
    </div>
  )
}

export function SentimentPanel({ ticker }: { ticker: string }) {
  const { data, loading } = useApi<Sentiment>(`/api/company/${ticker}/sentiment`)
  return (
    <Panel title="Sentiment drift · 10-Q" right={<Pill tone="warn">Not available yet</Pill>} className="h-full">
      {loading ? <Skeleton h={180} /> : (
        <>
          <p className="text-[12.5px] leading-relaxed text-muted">
            Compares the tone of the latest 10-Q with the previous one. {data?.reason} The panel will show the tone score change,
            the shift by section and a two-line insight once earlier filings are loaded.
          </p>
          <div className="mt-4 space-y-3">
            {['Tone score', 'MD&A', 'Risk factors', 'Legal'].map((k) => (
              <div key={k}>
                <div className="mb-1 flex justify-between text-[12px] text-faint"><span>{k}</span><span>{f.DASH}</span></div>
                <div className="relative h-1.5 rounded-full border border-dashed border-line"><div className="absolute left-1/2 top-[-3px] h-3 w-px bg-line" /></div>
              </div>
            ))}
          </div>
        </>
      )}
    </Panel>
  )
}

const LABEL_TONE: Record<string, string> = { Price: 'text-accent', Valuation: 'text-warn', Earnings: 'text-up', Estimates: 'text-up', Analysts: 'text-accent' }
export function QuickRead({ items }: { items: Company['quick_read'] }) {
  return (
    <Panel title="Quick read" right={<span className="text-[11px] text-faint">Rule-based summary of the data on this page</span>}>
      {items.length ? (
        <ul className="space-y-2.5">
          {items.map((b) => (
            <li key={b.label} className="flex gap-3 text-[13.5px] leading-snug">
              <span className={`w-20 shrink-0 text-[11px] font-semibold uppercase tracking-wider pt-0.5 ${LABEL_TONE[b.label] ?? 'text-muted'}`}>{b.label}</span>
              <span className="text-ink/90">{b.text}</span>
            </li>
          ))}
        </ul>
      ) : <p className="text-sm text-faint">Not enough data for a summary yet.</p>}
    </Panel>
  )
}

