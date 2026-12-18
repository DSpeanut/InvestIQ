"""StockAnalyst dashboard.   Run:  .venv/bin/streamlit run src/stockanalyst/dashboard/app.py
Layout: ticker picker, metric cards beside the sentiment-drift panel, a quick read and analysis tabs below,
and the analyst chat on the right. Reads the DuckDB file read-only; stop any ingestion run first."""
from __future__ import annotations

import sys
from pathlib import Path

import plotly.graph_objects as go
import streamlit as st

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))   # so `streamlit run` finds the package without install

from stockanalyst.config import ROOT                                    # noqa: E402
from stockanalyst.dashboard import agent, data                          # noqa: E402
from stockanalyst.dashboard import format as fmt                        # noqa: E402

DB = ROOT / "data" / "duckdb" / "stockanalyst.duckdb"
NAVY, BLUE, GREY, GREEN, RED = "#1F4E79", "#3B82C4", "#8A97A6", "#2E7D5B", "#B3443F"

st.set_page_config(page_title="StockAnalyst", page_icon="📈", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""
<style>
  .block-container {padding-top: 1.6rem; padding-bottom: 2rem; max-width: 1500px;}
  h1, h2, h3 {letter-spacing: -0.01em; color: #14202C;}
  [data-testid="stMetric"] {padding: 0.1rem 0;}
  [data-testid="stMetricLabel"] p {font-size: 0.78rem; color: #5B6B7B; text-transform: uppercase; letter-spacing: .04em;}
  [data-testid="stMetricValue"] {font-size: 1.6rem; font-weight: 600;}
  .muted {color: #5B6B7B; font-size: 0.85rem;}
  .tag {display:inline-block; padding: 1px 8px; border-radius: 10px; background:#E8EEF5; color:#1F4E79; font-size:.75rem;}
  footer, #MainMenu {visibility: hidden;}
</style>""", unsafe_allow_html=True)


@st.cache_data(ttl=600, show_spinner=False)
def q(name: str, *args):
    """Run one data.* function on a fresh read-only connection; cached for ten minutes."""
    con = data.connect(DB)
    try:
        return getattr(data, name)(con, *args)
    finally:
        con.close()


def chart_layout(fig: go.Figure, height: int = 330) -> go.Figure:
    fig.update_layout(height=height, margin=dict(l=0, r=0, t=10, b=0), template="plotly_white",
                      paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)", font=dict(size=12, color="#1B2733"),
                      legend=dict(orientation="h", y=1.12, x=0))
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(gridcolor="#E3E8EE")
    return fig


def period_label(p: tuple[int, str]) -> str:
    return f"Full year FY{p[0]}" if p[1] == "FY" else f"{p[1]} FY{p[0]}"


def table(df, **kw):
    st.dataframe(df, hide_index=True, width="stretch", **kw)


# ---- header: picker ----------------------------------------------------------------------------------------------
if not DB.exists():
    st.error("No database found. Run the ingestion first (see README).")
    st.stop()

universe = q("tickers")
as_of = q("data_as_of")
left, right = st.columns([7, 3], gap="large")

with left:
    top = st.columns([1.2, 1.2, 3.6])
    labels = {r.ticker: f"{r.ticker}  ·  {r.name}" for r in universe.itertuples()}
    ticker = top[0].selectbox("Company", list(labels), format_func=labels.get, index=list(labels).index("AAPL") if "AAPL" in labels else 0)
    periods = q("periods", ticker)
    period = top[1].selectbox("Fiscal period", periods, format_func=period_label, disabled=not periods)
    top[2].markdown(f"<div class='muted' style='padding-top:2rem'>Prices as of {as_of['prices']} · filings: SEC EDGAR · market data: Yahoo Finance (stand-in for a licensed feed)</div>",
                    unsafe_allow_html=True)

    info = universe[universe.ticker == ticker].iloc[0]
    snap = q("snapshot", ticker)

    # ---- company strip -------------------------------------------------------------------------------------------
    with st.container(border=True):
        st.markdown(f"### {info['name']}  <span class='tag'>{ticker}</span> <span class='tag'>{info['sector'] or fmt.DASH}</span>",
                    unsafe_allow_html=True)
        s = st.columns(6)
        s[0].metric("Price", fmt.price(snap.get("price")), fmt.pct(snap.get("day_change"), 2, signed=True) if snap.get("day_change") is not None else None)
        s[1].metric("Market cap", fmt.money(snap.get("market_cap")))
        s[2].metric("P/E (fwd)", fmt.mult(snap.get("pe_forward")))
        s[3].metric("EV/EBITDA", fmt.mult(snap.get("ev_ebitda")))
        s[4].metric("52-week range", f"{fmt.num(snap.get('low_52w'), 0)} – {fmt.num(snap.get('high_52w'), 0)}")
        s[5].metric("Next earnings", str(snap.get("next_earnings_date") or fmt.DASH))

    # ---- metric cards + sentiment drift --------------------------------------------------------------------------
    cards_col, sent_col = st.columns([2, 1], gap="medium")
    with cards_col:
        st.markdown("#### Key metrics" + (f"  <span class='muted'>· {period_label(period)}</span>" if period else ""), unsafe_allow_html=True)
        if period:
            now = q("metrics", ticker, *period)
            before = q("metrics", ticker, period[0] - 1, period[1])
            CARDS = [("revenue_growth_yoy", "Revenue growth", "pct"), ("gross_margin", "Gross margin", "pct"),
                     ("operating_margin", "Operating margin", "pct"), ("net_margin", "Net margin", "pct"),
                     ("free_cash_flow", "Free cash flow", "money"), ("debt_to_equity", "Debt / equity", "mult")]
            grid = [st.columns(3), st.columns(3)]
            for i, (key, label, kind) in enumerate(CARDS):
                v, p = now.get(key), before.get(key)
                with grid[i // 3][i % 3].container(border=True):
                    if v is None:
                        st.metric(label, fmt.DASH, help="This company does not report the inputs for this metric (common for banks).")
                        continue
                    if p is None:
                        delta, colour = None, "normal"
                    elif kind == "pct":
                        delta, colour = fmt.pp(v - p) + " vs prior year", "normal"
                    elif kind == "money":
                        delta, colour = fmt.pct(v / p - 1, 1, signed=True) + " vs prior year" if p else None, "normal"
                    else:
                        delta, colour = f"{v - p:+.2f}x vs prior year", "inverse"   # less debt is better
                    st.metric(label, {"pct": fmt.pct, "money": fmt.money, "mult": lambda x: fmt.num(x)}[kind](v), delta, delta_color=colour)
        else:
            st.info("No computed metrics for this company.")

    with sent_col:
        st.markdown("#### Sentiment drift")
        with st.container(border=True):
            n10q = q("ten_q_count", ticker)
            st.markdown("**Latest 10-Q vs previous**")
            st.markdown(f"<div class='muted'>Needs two 10-Qs on file; {ticker} has {n10q}. "
                        "Once the earlier filings are loaded, this panel will show the tone score change, the shift by section "
                        "(MD&A, risk factors, legal) and a two-line insight.</div>", unsafe_allow_html=True)
            for label in ("Tone score", "MD&A", "Risk factors", "Legal"):
                a, b = st.columns([2, 1])
                a.markdown(f"<span class='muted'>{label}</span>", unsafe_allow_html=True)
                b.markdown(f"<span class='muted'>{fmt.DASH}</span>", unsafe_allow_html=True)

    # ---- quick read (rule-based) ---------------------------------------------------------------------------------
    st.markdown("#### Quick read")
    with st.container(border=True):
        bullets: list[str] = []
        rets = q("period_returns", ticker)
        etf = q("sector_etf", ticker)
        if rets.get(ticker) is not None and rets.get("SPY") is not None:
            extra = f", the sector ({etf}) {fmt.pct(rets.get(etf), 1, True)}" if etf and rets.get(etf) is not None else ""
            bullets.append(f"**Price:** {fmt.pct(rets[ticker], 1, True)} over the window; the S&P 500 (SPY) {fmt.pct(rets['SPY'], 1, True)}{extra}.")
        peers = q("peer_valuation", ticker)
        if snap.get("pe_forward") and peers.get("pe_forward"):
            diff = snap["pe_forward"] / peers["pe_forward"] - 1
            bullets.append(f"**Valuation:** forward P/E {fmt.mult(snap['pe_forward'])} is {abs(diff) * 100:.0f}% {'above' if diff > 0 else 'below'} "
                           f"the sector median of {fmt.mult(peers['pe_forward'])} ({int(peers['n'])} peers in the watchlist).")
        eh = q("earnings_history", ticker)
        if not eh.empty and eh.surprise_pct.notna().any():
            last = eh.dropna(subset=["surprise_pct"]).iloc[-1]
            beats = int((eh.surprise_pct > 0).sum())
            bullets.append(f"**Earnings:** last quarter EPS surprise {fmt.pct(last.surprise_pct, 1, True)}; beat estimates in {beats} of the last {len(eh)} quarters.")
        rev = q("revisions", ticker)
        r0 = rev[rev.period == "0y"]
        if not r0.empty and r0.iloc[0].eps_now and r0.iloc[0].eps_90d:
            ch = r0.iloc[0].eps_now / r0.iloc[0].eps_90d - 1
            bullets.append(f"**Estimates:** current-year EPS consensus {fmt.pct(ch, 1, True)} over the last 90 days "
                           f"({int(r0.iloc[0].up_30d or 0)} analysts up, {int(r0.iloc[0].down_30d or 0)} down in 30 days).")
        if snap.get("target_mean") and snap.get("price"):
            bullets.append(f"**Analysts:** mean price target {fmt.price(snap['target_mean'])}, {fmt.pct(snap['target_mean'] / snap['price'] - 1, 1, True)} vs the current price.")
        st.markdown("\n".join(f"- {b}" for b in bullets) if bullets else "Not enough data for a summary yet.")
        st.caption("Rule-based summary of the data on this page. The analyst agent's write-up will appear here once it is connected.")

    # ---- analysis tabs -------------------------------------------------------------------------------------------
    st.markdown("#### Analysis")
    t1, t2, t3, t4 = st.tabs(["Price & valuation", "Estimates & ratings", "Filings & events", "Ownership & news"])

    with t1:
        c1, c2 = st.columns([3, 2], gap="large")
        px = q("rebased_prices", ticker)
        with c1:
            if px.empty:
                st.info("No price data.")
            else:
                fig = go.Figure()
                for name, colour, width in ((ticker, NAVY, 3), (etf, BLUE, 1.5), ("SPY", GREY, 1.5)):
                    sub = px[px.ticker == name]
                    if not sub.empty:
                        fig.add_scatter(x=sub.date, y=sub.indexed, name=name, mode="lines", line=dict(color=colour, width=width))
                st.markdown("<div class='muted'>Rebased to 100 at the start of the window</div>", unsafe_allow_html=True)
                st.plotly_chart(chart_layout(fig), width="stretch", config={"displayModeBar": False})
        with c2:
            rows = [("P/E trailing", fmt.mult(snap.get("pe_trailing"))), ("P/E forward", fmt.mult(snap.get("pe_forward"))),
                    ("Price / sales", fmt.mult(snap.get("ps"))), ("Price / book", fmt.mult(snap.get("pb"))),
                    ("EV / EBITDA", fmt.mult(snap.get("ev_ebitda"))), ("PEG", fmt.num(snap.get("peg"))),
                    ("Dividend yield", fmt.pct(snap.get("dividend_yield"), 2)), ("Beta", fmt.num(snap.get("beta"))),
                    ("Short % of float", fmt.pct(snap.get("short_pct_float"), 2)), ("Avg volume", fmt.count(snap.get("avg_volume")))]
            table({"Measure": [r[0] for r in rows], "Value": [r[1] for r in rows]})

    with t2:
        c1, c2 = st.columns(2, gap="large")
        with c1:
            st.markdown("**Consensus**")
            cons = q("consensus", ticker)
            if cons.empty:
                st.info("No consensus data.")
            else:
                disp = cons.assign(mean=[fmt.price(v) if m == "eps" else fmt.money(v) for v, m in zip(cons["mean"], cons.metric)],
                                   range=[f"{fmt.num(l)} – {fmt.num(h)}" if m == "eps" else f"{fmt.money(l)} – {fmt.money(h)}"
                                          for l, h, m in zip(cons.low, cons.high, cons.metric)],
                                   growth=[fmt.pct(g, 1, True) for g in cons.growth])[["period", "metric", "mean", "range", "analysts", "growth"]]
                table(disp)
            st.markdown("**EPS surprise by quarter**")
            if eh.empty:
                st.info("No earnings history.")
            else:
                fig = go.Figure(go.Bar(x=eh.quarter_end.astype(str), y=eh.surprise_pct * 100,
                                       marker_color=[GREEN if v >= 0 else RED for v in eh.surprise_pct.fillna(0)]))
                fig.update_yaxes(title="Surprise, %")
                st.plotly_chart(chart_layout(fig, 240), width="stretch", config={"displayModeBar": False})
        with c2:
            st.markdown("**Analyst ratings**")
            rt = q("ratings", ticker)
            if rt.empty:
                st.info("No ratings.")
            else:
                fig = go.Figure()
                for col, colour, label in (("strong_buy", "#1B5E43", "Strong buy"), ("buy", "#5FA383", "Buy"), ("hold", "#B8C2CC", "Hold"),
                                           ("sell", "#D98C88", "Sell"), ("strong_sell", RED, "Strong sell")):
                    fig.add_bar(x=rt.period, y=rt[col], name=label, marker_color=colour)
                fig.update_layout(barmode="stack")
                st.plotly_chart(chart_layout(fig, 260), width="stretch", config={"displayModeBar": False})
            st.markdown("**Recent analyst actions**")
            aa = q("analyst_actions", ticker)
            table(aa.assign(date=aa.date.dt.strftime("%Y-%m-%d"), price_target=aa.price_target.map(fmt.price))[["date", "firm", "action", "to_grade", "price_target"]] if not aa.empty else aa)

    with t3:
        st.markdown("**8-K events**")
        ev = q("events", ticker)
        if ev.empty:
            st.info("No 8-K events parsed.")
        else:
            ev = ev.assign(date=ev["date"].dt.strftime("%Y-%m-%d"))
            table(ev[["date", "item", "category", "summary", "officer", "action"]],
                  column_config={"summary": st.column_config.TextColumn(width="large")})
        st.markdown("**Filings on file**")
        fl = q("filings", ticker)
        table(fl.assign(filing_date=fl["filing_date"].dt.strftime("%Y-%m-%d"), report_date=fl["report_date"].dt.strftime("%Y-%m-%d")),
              column_config={"url": st.column_config.LinkColumn("link", display_text="open on SEC.gov")})

    with t4:
        c1, c2 = st.columns(2, gap="large")
        with c1:
            st.markdown("**Top institutional holders**")
            h = q("holders", ticker)
            table(h.assign(shares=h["shares"].map(fmt.count), pct_held=h["pct_held"].map(lambda x: fmt.pct(x, 2)),
                           pct_change=h["pct_change"].map(lambda x: fmt.pct(x, 2, True))).rename(columns={"pct_held": "% held", "pct_change": "change"})
                  [["holder", "shares", "% held", "change"]] if not h.empty else h)
            st.markdown("**Insider transactions (window)**")
            ins = q("insiders", ticker)
            table(ins.assign(date=ins.date.astype(str), value=ins.value.map(fmt.money), shares=ins.shares.map(fmt.count))[["date", "insider", "shares", "value", "text"]] if not ins.empty else ins)
            if ins.empty:
                st.caption("No insider transactions in the ingested window.")
        with c2:
            st.markdown("**News**")
            nw = q("news", ticker)
            for r in nw.itertuples():
                st.markdown(f"[{r.title}]({r.url})  \n<span class='muted'>{r.publisher} · {str(r.published)[:16]}</span>", unsafe_allow_html=True)
            if nw.empty:
                st.caption("No news in the ingested window.")

# ---- chat panel ---------------------------------------------------------------------------------------------------
with right:
    st.markdown("#### Ask the analyst")
    history = st.session_state.setdefault("chat", {}).setdefault(ticker, [])
    box = st.container(height=640, border=True)
    with box:
        if not history:
            st.markdown(f"<div class='muted'>Ask about {ticker}: results, risks, how it compares with peers…</div>", unsafe_allow_html=True)
        for m in history:
            with st.chat_message(m["role"]):
                st.markdown(m["content"])
    if question := st.chat_input(f"Ask about {ticker}"):
        history.append({"role": "user", "content": question})
        history.append({"role": "assistant", "content": agent.answer(ticker, question, history[:-1])})
        st.rerun()
