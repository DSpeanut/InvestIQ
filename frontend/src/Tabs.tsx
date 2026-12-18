import { useMemo, useState } from 'react'
import type { Company, Filings, Market, Ownership, Prices } from './api'
import { useApi } from './api'
import { Chart, C, axisX, axisY } from './Chart'
import type { Option } from './Chart'
import * as f from './format'
import { ErrorNote, Panel, Pill, Skeleton, Table } from './ui'

function Load<T>({ path, children, h = 320 }: { path: string; children: (d: T) => React.ReactNode; h?: number }) {
  const { data, error, loading } = useApi<T>(path)
  if (error) return <ErrorNote msg={error} />
  if (loading || !data) return <Skeleton h={h} />
  return <>{children(data)}</>
}

const Seg = ({ options, value, onChange }: { options: [string, string][]; value: string; onChange: (v: string) => void }) => (
  <div className="inline-flex rounded-lg border border-line bg-bg p-0.5">
    {options.map(([k, label]) => (
      <button key={k} onClick={() => onChange(k)} className={`rounded-md px-3 py-1 text-[12px] font-medium transition-colors ${value === k ? 'bg-raised text-ink' : 'text-muted hover:text-ink'}`}>{label}</button>
    ))}
  </div>
)

// ---- price & valuation ------------------------------------------------------------------------------------------
function PriceChart({ d, ticker }: { d: Prices; ticker: string }) {
  const [view, setView] = useState('relative')
  const option = useMemo<Option>(() => {
    if (view === 'relative') {
      const names = [ticker, d.etf, 'SPY'].filter(Boolean) as string[]
      const dates = [...new Set(d.rebased.map((r) => r.date))].sort()
      const series = names.map((n, i) => ({
        name: n, type: 'line', showSymbol: false, smooth: 0.15,
        lineStyle: { width: i === 0 ? 2.6 : 1.4, color: [C.accent, '#8b7cf6', C.grey][i], type: i === 2 ? 'dashed' : 'solid' },
        itemStyle: { color: [C.accent, '#8b7cf6', C.grey][i] },
        data: dates.map((dt) => d.rebased.find((r) => r.ticker === n && r.date === dt)?.indexed ?? null),
      }))
      return { grid: { left: 44, right: 16, top: 36, bottom: 28 }, legend: { top: 0, left: 0, textStyle: { color: C.muted }, icon: 'roundRect', itemHeight: 3 },
        xAxis: { type: 'category', data: dates.map((x) => x.slice(5, 10)), ...axisX, boundaryGap: false }, yAxis: { type: 'value', scale: true, ...axisY }, series }
    }
    const dates = d.bars.map((b) => b.date.slice(0, 10))
    return {
      grid: [{ left: 52, right: 16, top: 12, height: '62%' }, { left: 52, right: 16, top: '78%', height: '14%' }],
      axisPointer: { link: [{ xAxisIndex: 'all' }] },
      xAxis: [{ type: 'category', data: dates, ...axisX, gridIndex: 0, axisLabel: { show: false } }, { type: 'category', data: dates, ...axisX, gridIndex: 1, axisLabel: { color: C.muted, formatter: (v: string) => v.slice(5) } }],
      yAxis: [{ type: 'value', scale: true, ...axisY, gridIndex: 0 }, { type: 'value', ...axisY, gridIndex: 1, splitNumber: 2, axisLabel: { show: false }, splitLine: { show: false } }],
      series: [
        { type: 'candlestick', xAxisIndex: 0, yAxisIndex: 0, data: d.bars.map((b) => [b.open, b.close, b.low, b.high]),
          itemStyle: { color: C.up, color0: C.down, borderColor: C.up, borderColor0: C.down } },
        { type: 'bar', xAxisIndex: 1, yAxisIndex: 1, data: d.bars.map((b) => ({ value: b.volume, itemStyle: { color: (b.close ?? 0) >= (b.open ?? 0) ? C.up + '88' : C.down + '88' } })) },
      ],
    }
  }, [d, ticker, view])
  return (
    <Panel title={view === 'relative' ? 'Relative performance (rebased to 100)' : 'Price & volume'} right={<Seg options={[['relative', 'Relative'], ['candles', 'Candles']]} value={view} onChange={setView} />}>
      {d.bars.length ? <Chart option={option} height={340} /> : <p className="py-10 text-center text-sm text-faint">No price data.</p>}
    </Panel>
  )
}

export function PriceTab({ company }: { company: Company }) {
  const s = company.snapshot
  const rows: [string, string][] = [['P/E trailing', f.mult(s.pe_trailing)], ['P/E forward', f.mult(s.pe_forward)], ['Price / sales', f.mult(s.ps)], ['Price / book', f.mult(s.pb)],
    ['EV / EBITDA', f.mult(s.ev_ebitda)], ['PEG', f.num(s.peg)], ['Dividend yield', f.pct(s.dividend_yield, 2)], ['Beta', f.num(s.beta)],
    ['Short % of float', f.pct(s.short_pct_float, 2)], ['Avg volume', f.count(s.avg_volume)]]
  return (
    <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_280px]">
      <Load<Prices> path={`/api/company/${company.ticker}/prices`}>{(d) => <PriceChart d={d} ticker={company.ticker} />}</Load>
      <Panel title="Valuation">
        <dl>{rows.map(([k, v]) => <div key={k} className="flex justify-between border-b border-line/60 py-2 text-[13px] last:border-0"><dt className="text-muted">{k}</dt><dd className="num font-medium">{v}</dd></div>)}</dl>
      </Panel>
    </div>
  )
}

// ---- estimates & ratings ---------------------------------------------------------------------------------------
const PERIODS: Record<string, string> = { '0q': 'Current quarter', '+1q': 'Next quarter', '0y': 'Current year', '+1y': 'Next year' }

function TargetBar({ s }: { s: Company['snapshot'] }) {
  const { target_low: lo, target_high: hi, target_mean: mean, price } = s
  if (lo == null || hi == null || hi <= lo) return <p className="text-sm text-faint">No price target data.</p>
  const at = (x: number) => `${Math.min(100, Math.max(0, ((x - lo) / (hi - lo)) * 100))}%`
  return (
    <div>
      <div className="relative mt-6 h-2 rounded-full bg-line">
        <div className="absolute inset-y-0 rounded-full bg-accent/30" style={{ left: 0, right: 0 }} />
        {mean != null && <div className="absolute -top-5 -translate-x-1/2 text-[11px] text-accent" style={{ left: at(mean) }}>mean {f.price(mean)}</div>}
        {mean != null && <div className="absolute top-1/2 h-4 w-1 -translate-x-1/2 -translate-y-1/2 rounded bg-accent" style={{ left: at(mean) }} />}
        {price != null && <div className="absolute top-1/2 h-4 w-1 -translate-x-1/2 -translate-y-1/2 rounded bg-warn" style={{ left: at(price) }} />}
      </div>
      <div className="num mt-2 flex justify-between text-[12px] text-muted"><span>Low {f.price(lo)}</span><span className="text-warn">Price {f.price(price)}</span><span>High {f.price(hi)}</span></div>
      {mean != null && price ? <p className="mt-3 text-[13px] text-muted">Mean target is <b className={mean >= price ? 'text-up' : 'text-down'}>{f.pct(mean / price - 1, 1, true)}</b> vs the current price.</p> : null}
    </div>
  )
}

function MarketView({ d, company }: { d: Market; company: Company }) {
  const surprise = useMemo<Option>(() => ({
    grid: { left: 40, right: 8, top: 16, bottom: 26 }, tooltip: { trigger: 'axis', valueFormatter: (v: number) => `${v.toFixed(1)}%` },
    xAxis: { type: 'category', data: d.earnings.map((e) => e.quarter_end.slice(0, 7)), ...axisX }, yAxis: { type: 'value', ...axisY, axisLabel: { color: C.muted, formatter: '{value}%' } },
    series: [{ type: 'bar', barMaxWidth: 34, data: d.earnings.map((e) => ({ value: e.surprise_pct == null ? null : e.surprise_pct * 100, itemStyle: { color: (e.surprise_pct ?? 0) >= 0 ? C.up : C.down, borderRadius: [4, 4, 0, 0] } })) }],
  }), [d.earnings])
  const ratings = useMemo<Option>(() => {
    const order = ['-3m', '-2m', '-1m', '0m']
    const rows = [...d.ratings].sort((a, b) => order.indexOf(a.period) - order.indexOf(b.period))
    const mk = (name: string, key: 'strong_buy' | 'buy' | 'hold' | 'sell' | 'strong_sell', color: string) => ({ name, type: 'bar', stack: 'r', barMaxWidth: 46, itemStyle: { color }, data: rows.map((r) => r[key]) })
    return { grid: { left: 30, right: 8, top: 34, bottom: 26 }, legend: { top: 0, left: 0, textStyle: { color: C.muted }, icon: 'roundRect', itemHeight: 8, itemWidth: 10 },
      xAxis: { type: 'category', data: rows.map((r) => (r.period === '0m' ? 'Now' : r.period)), ...axisX }, yAxis: { type: 'value', ...axisY },
      series: [mk('Strong buy', 'strong_buy', '#15803d'), mk('Buy', 'buy', C.up), mk('Hold', 'hold', '#64748b'), mk('Sell', 'sell', '#f59e8b'), mk('Strong sell', 'strong_sell', C.down)] }
  }, [d.ratings])
  const periods = ['0q', '+1q', '0y', '+1y']
  const cons = periods.map((p) => ({ p, eps: d.consensus.find((c) => c.period === p && c.metric === 'eps'), rev: d.consensus.find((c) => c.period === p && c.metric === 'revenue') })).filter((r) => r.eps || r.rev)
  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <Panel title="Consensus estimates" className="xl:col-span-2">
        <Table cols={[
          { key: 'p', label: 'Period', render: (r) => PERIODS[r.p] },
          { key: 'eps', label: 'EPS', align: 'right', render: (r) => f.price(r.eps?.mean) },
          { key: 'rng', label: 'EPS range', align: 'right', render: (r) => `${f.num(r.eps?.low)} – ${f.num(r.eps?.high)}` },
          { key: 'g', label: 'EPS growth', align: 'right', render: (r) => <span className={(r.eps?.growth ?? 0) >= 0 ? 'text-up' : 'text-down'}>{f.pct(r.eps?.growth, 1, true)}</span> },
          { key: 'rev', label: 'Revenue', align: 'right', render: (r) => f.money(r.rev?.mean) },
          { key: 'rg', label: 'Rev growth', align: 'right', render: (r) => <span className={(r.rev?.growth ?? 0) >= 0 ? 'text-up' : 'text-down'}>{f.pct(r.rev?.growth, 1, true)}</span> },
          { key: 'n', label: 'Analysts', align: 'right', render: (r) => f.count(r.eps?.analysts ?? r.rev?.analysts) },
        ]} rows={cons} empty="No consensus data." />
      </Panel>
      <Panel title="EPS surprise by quarter">{d.earnings.length ? <Chart option={surprise} height={230} /> : <p className="py-8 text-center text-sm text-faint">No earnings history.</p>}</Panel>
      <Panel title="Analyst ratings">{d.ratings.length ? <Chart option={ratings} height={230} /> : <p className="py-8 text-center text-sm text-faint">No ratings.</p>}</Panel>
      <Panel title="Price target"><TargetBar s={company.snapshot} /></Panel>
      <Panel title="EPS estimate revisions">
        <Table cols={[
          { key: 'period', label: 'Period', render: (r) => PERIODS[r.period] ?? r.period },
          { key: 'eps_now', label: 'Now', align: 'right', render: (r) => f.num(r.eps_now) },
          { key: 'eps_30d', label: '30d ago', align: 'right', render: (r) => f.num(r.eps_30d) },
          { key: 'eps_90d', label: '90d ago', align: 'right', render: (r) => f.num(r.eps_90d) },
          { key: 'ch', label: '90d change', align: 'right', render: (r) => { const c = r.eps_now && r.eps_90d ? r.eps_now / r.eps_90d - 1 : null; return <span className={(c ?? 0) >= 0 ? 'text-up' : 'text-down'}>{f.pct(c, 1, true)}</span> } },
          { key: 'ud', label: 'Up / down', align: 'right', render: (r) => `${f.count(r.up_30d)} / ${f.count(r.down_30d)}` },
        ]} rows={d.revisions} empty="No revision data." />
      </Panel>
      <Panel title="Recent analyst actions" className="xl:col-span-2">
        <Table cols={[
          { key: 'date', label: 'Date', render: (r) => f.day(r.date) }, { key: 'firm', label: 'Firm' }, { key: 'action', label: 'Action' },
          { key: 'g', label: 'Grade', render: (r) => (r.from_grade && r.from_grade !== r.to_grade ? `${r.from_grade} → ${r.to_grade}` : r.to_grade ?? f.DASH) },
          { key: 'pt', label: 'Price target', align: 'right', render: (r) => f.price(r.price_target) },
        ]} rows={d.actions} empty="No analyst actions in the window." />
      </Panel>
    </div>
  )
}
export const MarketTab = ({ company }: { company: Company }) => <Load<Market> path={`/api/company/${company.ticker}/market`} h={520}>{(d) => <MarketView d={d} company={company} />}</Load>

// ---- filings & events -------------------------------------------------------------------------------------------
const Link = ({ href, children }: { href: string; children: React.ReactNode }) => <a href={href} target="_blank" rel="noopener noreferrer" className="text-accent hover:underline">{children}</a>
export const FilingsTab = ({ company }: { company: Company }) => (
  <Load<Filings> path={`/api/company/${company.ticker}/filings`} h={300}>{(d) => (
    <div className="grid gap-4">
      <Panel title="8-K events"><Table cols={[
        { key: 'date', label: 'Date', render: (r) => f.day(r.date) }, { key: 'item', label: 'Item' },
        { key: 'category', label: 'Category', render: (r) => <Pill>{r.category.replace('_', ' ')}</Pill> },
        { key: 'summary', label: 'Summary', render: (r) => <span className="font-sans text-ink/90">{r.summary}</span> },
        { key: 'officer', label: 'Officer', render: (r) => r.officer ?? f.DASH }, { key: 'url', label: '', render: (r) => <Link href={r.url}>Open</Link> },
      ]} rows={d.events} empty="No 8-K events parsed." /></Panel>
      <Panel title="Filings on file"><Table cols={[
        { key: 'form', label: 'Form', render: (r) => <Pill tone="accent">{r.form}</Pill> }, { key: 'filing_date', label: 'Filed', render: (r) => f.day(r.filing_date) },
        { key: 'report_date', label: 'Period end', render: (r) => f.day(r.report_date) }, { key: 'url', label: '', render: (r) => <Link href={r.url}>Open on SEC.gov</Link> },
      ]} rows={d.filings} /></Panel>
    </div>
  )}</Load>
)

// ---- ownership & news ------------------------------------------------------------------------------------------
export const OwnershipTab = ({ company }: { company: Company }) => (
  <Load<Ownership> path={`/api/company/${company.ticker}/ownership`} h={420}>{(d) => (
    <div className="grid gap-4 xl:grid-cols-2">
      <Panel title="Top institutional holders"><Table cols={[
        { key: 'holder', label: 'Holder' }, { key: 'shares', label: 'Shares', align: 'right', render: (r) => f.count(r.shares) },
        { key: 'pct_held', label: '% held', align: 'right', render: (r) => f.pct(r.pct_held, 2) },
        { key: 'pct_change', label: 'Change', align: 'right', render: (r) => <span className={(r.pct_change ?? 0) >= 0 ? 'text-up' : 'text-down'}>{f.pct(r.pct_change, 2, true)}</span> },
      ]} rows={d.holders} empty="No holder data." /></Panel>
      <Panel title="News">
        {d.news.length ? <ul className="divide-y divide-line/60">{d.news.map((n) => (
          <li key={n.url} className="py-2.5"><a href={n.url} target="_blank" rel="noopener noreferrer" className="text-[13.5px] font-medium text-ink hover:text-accent">{n.title}</a>
            <div className="mt-0.5 text-[11.5px] text-faint">{n.publisher} · {n.published ? n.published.slice(0, 16).replace('T', ' ') : ''}</div></li>))}</ul>
          : <p className="py-6 text-center text-sm text-faint">No news in the ingested window.</p>}
      </Panel>
      <Panel title="Insider transactions (window)" className="xl:col-span-2"><Table cols={[
        { key: 'date', label: 'Date', render: (r) => f.day(r.date) }, { key: 'insider', label: 'Insider' }, { key: 'position', label: 'Position', render: (r) => r.position ?? f.DASH },
        { key: 'shares', label: 'Shares', align: 'right', render: (r) => f.count(r.shares) }, { key: 'value', label: 'Value', align: 'right', render: (r) => f.money(r.value) },
        { key: 'text', label: 'Detail', render: (r) => r.text || r.transaction || f.DASH },
      ]} rows={d.insiders} empty="No insider transactions in the ingested window." /></Panel>
    </div>
  )}</Load>
)
