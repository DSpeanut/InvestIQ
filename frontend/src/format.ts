// Number formatting. Missing values show as an en dash, never as "null" or "NaN".
export const DASH = '–'
type N = number | null | undefined
const missing = (x: N): x is null | undefined => x == null || Number.isNaN(x)

export function money(x: N, digits = 1): string {
  if (missing(x)) return DASH
  const a = Math.abs(x), sign = x < 0 ? '-' : ''
  for (const [limit, suffix] of [[1e12, 'T'], [1e9, 'B'], [1e6, 'M']] as const)
    if (a >= limit) return `${sign}$${(a / limit).toFixed(digits)}${suffix}`
  return `${sign}$${a.toLocaleString('en-US', { maximumFractionDigits: 0 })}`
}
export const price = (x: N) => (missing(x) ? DASH : `$${x.toLocaleString('en-US', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`)
export const pct = (x: N, digits = 1, signed = false) => (missing(x) ? DASH : `${signed && x > 0 ? '+' : ''}${(x * 100).toFixed(digits)}%`)
export const pp = (x: N, digits = 1) => (missing(x) ? DASH : `${x > 0 ? '+' : ''}${(x * 100).toFixed(digits)} pp`)
export const mult = (x: N, digits = 1) => (missing(x) ? DASH : `${x.toFixed(digits)}x`)
export const num = (x: N, digits = 2) => (missing(x) ? DASH : x.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits }))
export const count = (x: N) => (missing(x) ? DASH : Math.round(x).toLocaleString('en-US'))
export const day = (iso: string | null | undefined) => (iso ? iso.slice(0, 10) : DASH)
export const periodLabel = (p: { fy: number; fp: string }) => (p.fp === 'FY' ? `Full year FY${p.fy}` : `${p.fp} FY${p.fy}`)
