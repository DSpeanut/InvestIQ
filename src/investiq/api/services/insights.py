"""The rule-based 'quick read': a few plain sentences computed from the data. One source for every UI."""
from __future__ import annotations

from investiq.core import queries as data
from investiq.api.services import format as fmt


def quick_read(con, ticker: str) -> list[dict[str, str]]:
    snap = data.snapshot(con, ticker)
    out: list[dict[str, str]] = []

    rets, etf = data.period_returns(con, ticker), data.sector_etf(con, ticker)
    if rets.get(ticker) is not None and rets.get("SPY") is not None:
        extra = f", the sector ({etf}) {fmt.pct(rets.get(etf), 1, True)}" if etf and rets.get(etf) is not None else ""
        out.append({"label": "Price", "text": f"{fmt.pct(rets[ticker], 1, True)} over the window; the S&P 500 (SPY) {fmt.pct(rets['SPY'], 1, True)}{extra}."})

    peers = data.peer_valuation(con, ticker)
    if snap.get("pe_forward") and peers.get("pe_forward"):
        diff = snap["pe_forward"] / peers["pe_forward"] - 1
        out.append({"label": "Valuation", "text": f"Forward P/E {fmt.mult(snap['pe_forward'])} is {abs(diff) * 100:.0f}% "
                    f"{'above' if diff > 0 else 'below'} the sector median of {fmt.mult(peers['pe_forward'])} ({int(peers['n'])} peers in the watchlist)."})

    eh = data.earnings_history(con, ticker)
    if not eh.empty and eh.surprise_pct.notna().any():
        last = eh.dropna(subset=["surprise_pct"]).iloc[-1]
        out.append({"label": "Earnings", "text": f"Last quarter EPS surprise {fmt.pct(last.surprise_pct, 1, True)}; "
                    f"beat estimates in {int((eh.surprise_pct > 0).sum())} of the last {len(eh)} quarters."})

    rev = data.revisions(con, ticker)
    r0 = rev[rev.period == "0y"]
    if not r0.empty and r0.iloc[0].eps_now and r0.iloc[0].eps_90d:
        r = r0.iloc[0]
        out.append({"label": "Estimates", "text": f"Current-year EPS consensus {fmt.pct(r.eps_now / r.eps_90d - 1, 1, True)} over the last 90 days "
                    f"({int(r.up_30d or 0)} analysts up, {int(r.down_30d or 0)} down in 30 days)."})

    if snap.get("target_mean") and snap.get("price"):
        out.append({"label": "Analysts", "text": f"Mean price target {fmt.price(snap['target_mean'])}, "
                    f"{fmt.pct(snap['target_mean'] / snap['price'] - 1, 1, True)} vs the current price."})
    return out
