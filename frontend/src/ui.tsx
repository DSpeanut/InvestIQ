import type { ReactNode } from 'react'

export function Panel({ title, right, children, className = '' }: { title?: ReactNode; right?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`rounded-xl border border-line bg-panel ${className}`}>
      {title && (
        <header className="flex items-center justify-between px-4 pt-3.5 pb-1">
          <h3 className="text-[13px] font-semibold tracking-wide text-ink">{title}</h3>
          {right}
        </header>
      )}
      <div className="p-4 pt-3">{children}</div>
    </section>
  )
}

export function Pill({ children, tone = 'neutral' }: { children: ReactNode; tone?: 'neutral' | 'up' | 'down' | 'accent' | 'warn' }) {
  const tones = { neutral: 'bg-raised text-muted', up: 'bg-up/10 text-up', down: 'bg-down/10 text-down', accent: 'bg-accent/10 text-accent', warn: 'bg-warn/10 text-warn' }
  return <span className={`num inline-flex items-center rounded-md px-1.5 py-0.5 text-[11px] font-medium ${tones[tone]}`}>{children}</span>
}

export type Col<T> = { key: string; label: string; align?: 'right'; render?: (row: T) => ReactNode }
export function Table<T>({ cols, rows, empty = 'No data' }: { cols: Col<T>[]; rows: T[]; empty?: string }) {
  if (!rows.length) return <p className="py-6 text-center text-sm text-faint">{empty}</p>
  return (
    <div className="overflow-x-auto">
      <table className="w-full border-collapse text-[13px]">
        <thead>
          <tr>{cols.map((c) => <th key={c.key} className={`whitespace-nowrap border-b border-line px-3 py-2 text-[11px] font-medium uppercase tracking-wider text-faint ${c.align === 'right' ? 'text-right' : 'text-left'}`}>{c.label}</th>)}</tr>
        </thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={i} className="hover:bg-raised/60">
              {cols.map((c) => (
                <td key={c.key} className={`num whitespace-nowrap border-b border-line/60 px-3 py-2 ${c.align === 'right' ? 'text-right' : 'text-left'}`}>
                  {c.render ? c.render(r) : String((r as Record<string, unknown>)[c.key] ?? '–')}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

export const Skeleton = ({ h = 80 }: { h?: number }) => <div className="animate-pulse rounded-lg bg-raised/70" style={{ height: h }} />
export const ErrorNote = ({ msg }: { msg: string }) => <p className="rounded-lg border border-down/30 bg-down/5 p-3 text-sm text-down">Could not load data: {msg}</p>
