import { useEffect, useState } from 'react'
import type { Company, Period, Ticker } from './api'
import { useApi } from './api'
import { Chat } from './Chat'
import { Header } from './Header'
import { CompanyStrip, Metrics, QuickRead, SentimentPanel } from './Overview'
import { FilingsTab, MarketTab, OwnershipTab, PriceTab } from './Tabs'
import { ErrorNote, Skeleton } from './ui'

const TABS = [['price', 'Price & valuation'], ['market', 'Estimates & ratings'], ['filings', 'Filings & events'], ['owners', 'Ownership & news']] as const
type TabKey = (typeof TABS)[number][0]

export default function App() {
  const [ticker, setTicker] = useState(() => window.location.hash.slice(1).toUpperCase() || 'AAPL')
  const [period, setPeriod] = useState<Period | null>(null)
  const [tab, setTab] = useState<TabKey>('price')
  const tickers = useApi<Ticker[]>('/api/tickers')
  const q = period ? `?fy=${period.fy}&fp=${encodeURIComponent(period.fp)}` : ''
  const company = useApi<Company>(`/api/company/${ticker}${q}`)

  useEffect(() => { window.location.hash = ticker }, [ticker])
  useEffect(() => { document.title = `${ticker} · investIQ` }, [ticker])
  // Keep the last good company on screen while a new one loads, so the page does not flash empty.
  const [shown, setShown] = useState<Company | null>(null)
  useEffect(() => { if (company.data && company.data.ticker === ticker) setShown(company.data) }, [company.data, ticker])
  const c = shown

  const choose = (t: string) => { setTicker(t); setPeriod(null) }
  return (
    <div className="min-h-full">
      <Header tickers={tickers.data ?? []} ticker={ticker} onTicker={choose} periods={c?.periods ?? []} period={c?.period ?? null} onPeriod={setPeriod} />
      <main className="mx-auto grid max-w-[1700px] gap-5 p-5 xl:grid-cols-[minmax(0,1fr)_390px]">
        <div className="min-w-0 space-y-5">
          {company.error && <ErrorNote msg={company.error} />}
          {!c ? <><Skeleton h={150} /><Skeleton h={300} /></> : (
            <div className={`space-y-5 transition-opacity ${company.loading ? 'opacity-60' : ''}`}>
              <CompanyStrip company={c} />
              <div className="grid gap-5 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
                <Metrics company={c} />
                <SentimentPanel ticker={c.ticker} />
              </div>
              <QuickRead items={c.quick_read} />
              <div>
                <div className="mb-4 flex gap-1 border-b border-line">
                  {TABS.map(([k, label]) => (
                    <button key={k} onClick={() => setTab(k)} className={`-mb-px border-b-2 px-4 py-2.5 text-[13px] font-medium transition-colors ${tab === k ? 'border-accent text-ink' : 'border-transparent text-muted hover:text-ink'}`}>{label}</button>
                  ))}
                </div>
                <div key={`${c.ticker}-${tab}`}>
                  {tab === 'price' && <PriceTab company={c} />}
                  {tab === 'market' && <MarketTab company={c} />}
                  {tab === 'filings' && <FilingsTab company={c} />}
                  {tab === 'owners' && <OwnershipTab company={c} />}
                </div>
              </div>
            </div>
          )}
        </div>
        <div className="xl:sticky xl:top-[76px] xl:h-[calc(100vh-96px)]"><Chat ticker={ticker} /></div>
      </main>
    </div>
  )
}
