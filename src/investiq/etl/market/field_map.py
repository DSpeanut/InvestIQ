"""Bloomberg and FactSet field names mapped to our market-data columns.

The mnemonics are the ones desks use day to day, written from memory: check any you rely on against your terminal.
Edit freely; `field_map` is a plain table."""
from __future__ import annotations

FIELD_MAP: list[tuple[str, str, str, str, str]] = [
    # (vendor, field, table, column, description)
    ("bloomberg", "PX_OPEN", "prices_daily", "open", "Opening price"),
    ("bloomberg", "PX_HIGH", "prices_daily", "high", "Day high"),
    ("bloomberg", "PX_LOW", "prices_daily", "low", "Day low"),
    ("bloomberg", "PX_LAST", "prices_daily", "close", "Last / closing price"),
    ("bloomberg", "PX_VOLUME", "prices_daily", "volume", "Volume traded"),
    ("bloomberg", "CUR_MKT_CAP", "market_snapshot", "market_cap", "Current market capitalisation"),
    ("bloomberg", "EQY_SH_OUT", "market_snapshot", "shares_out", "Shares outstanding"),
    ("bloomberg", "EQY_FLOAT", "market_snapshot", "float_shares", "Free float"),
    ("bloomberg", "BETA_RAW_OVERRIDABLE", "market_snapshot", "beta", "Beta"),
    ("bloomberg", "HIGH_52WEEK", "market_snapshot", "high_52w", "52-week high"),
    ("bloomberg", "LOW_52WEEK", "market_snapshot", "low_52w", "52-week low"),
    ("bloomberg", "VOLUME_AVG_30D", "market_snapshot", "avg_volume", "Average volume"),
    ("bloomberg", "EQY_DVD_YLD_IND", "market_snapshot", "dividend_yield", "Indicated dividend yield"),
    ("bloomberg", "PE_RATIO", "valuation_snapshot", "pe_trailing", "Price / trailing earnings"),
    ("bloomberg", "BEST_PE_RATIO", "valuation_snapshot", "pe_forward", "Price / consensus forward earnings"),
    ("bloomberg", "PX_TO_BOOK_RATIO", "valuation_snapshot", "pb", "Price / book"),
    ("bloomberg", "CURRENT_EV_TO_T12M_EBITDA", "valuation_snapshot", "ev_ebitda", "EV / trailing EBITDA"),
    ("bloomberg", "SHORT_INT", "short_interest", "shares_short", "Short interest"),
    ("bloomberg", "SHORT_INT_RATIO", "short_interest", "short_ratio", "Days to cover"),
    ("bloomberg", "BEST_EPS", "consensus_estimates", "mean", "Consensus EPS (metric = eps)"),
    ("bloomberg", "BEST_SALES", "consensus_estimates", "mean", "Consensus revenue (metric = revenue)"),
    ("bloomberg", "BEST_TARGET_PRICE", "price_targets", "mean", "Consensus price target"),
    ("bloomberg", "EXPECTED_REPORT_DT", "earnings_calendar", "next_earnings_date", "Next earnings date"),
    ("bloomberg", "EARN_SURPRISE_PCT", "earnings_history", "surprise_pct", "EPS surprise"),
    ("factset", "P_PRICE", "prices_daily", "close", "Closing price"),
    ("factset", "P_VOLUME", "prices_daily", "volume", "Volume"),
    ("factset", "P_PRICE_HIGH", "prices_daily", "high", "Day high"),
    ("factset", "P_PRICE_LOW", "prices_daily", "low", "Day low"),
    ("factset", "FG_MKT_VALUE", "market_snapshot", "market_cap", "Market value"),
    ("factset", "FG_PE", "valuation_snapshot", "pe_trailing", "P/E"),
    ("factset", "FG_PBK", "valuation_snapshot", "pb", "Price / book"),
    ("factset", "FE_ESTIMATE", "consensus_estimates", "mean", "Consensus estimate (mean)"),
    ("factset", "FE_HIGH", "consensus_estimates", "high", "Consensus estimate (high)"),
    ("factset", "FE_LOW", "consensus_estimates", "low", "Consensus estimate (low)"),
    ("factset", "FE_NUM_EST", "consensus_estimates", "analysts", "Number of estimates"),
    ("factset", "FE_TARGET_PRICE", "price_targets", "mean", "Consensus price target"),
]
