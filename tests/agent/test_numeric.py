import pytest

from investiq.agent.guardrails.citations import check_citations
from investiq.agent.guardrails.numeric import unsupported_figures

DATA = [0.151, 3.41e12, 28.52, 383285e6, 150.0, 0.0462]


@pytest.mark.parametrize("text", [
    "Margin was 15.1%.", "Margin was 15%.", "Market cap is $3.4T.", "Market cap $3.41 trillion", "P/E of 28.5x",
    "Revenue 383,285", "Revenue $383.3 billion", "Price $150.00", "Yield 4.62%",
    "In FY2026 and Q3 2026, per the 10-K filed 2026-11-01, there are 3 risks [t1].", "1. first point", "Updated 18 December 2026",
])
def test_supported_or_ignored_figures_pass(text):
    assert unsupported_figures(text, DATA) == []


@pytest.mark.parametrize("text, bad", [
    ("Margin was 25.1%.", ["25.1%"]), ("P/E of 40x", ["40x"]), ("Revenue 999,999", ["999,999"]),
    ("Price $200", ["$200"]), ("Growth of 12%", ["12%"]),
])
def test_unsupported_figures_are_reported(text, bad):
    assert unsupported_figures(text, DATA) == bad


def test_citations():
    assert check_citations("Margin 15.1% [t1].", {"t1"}) == []
    assert "t9" in check_citations("Margin 15.1% [t9].", {"t1"})[0]
    assert "cites no tool result" in check_citations("Margin 15.1%.", {"t1"})[0]
    assert check_citations("No figures here.", set()) == []
