import pytest
from langchain_core.messages import HumanMessage

from investiq.agent.tools.calc import calc
from investiq.agent.tools.registry import ToolRegistry, default_registry
from tests.agent.fakes import scripted, tool_call


def test_calc_operations():
    assert calc.invoke({"op": "ratio", "values": [6, 3]})["value"] == 2
    assert calc.invoke({"op": "pct_change", "values": [100, 112]})["value"] == pytest.approx(0.12)
    assert calc.invoke({"op": "pct_change", "values": [-50, -25]})["value"] == pytest.approx(0.5)
    assert calc.invoke({"op": "difference", "values": [10, 4]})["value"] == 6
    assert calc.invoke({"op": "sum", "values": [1, 2, 3]})["value"] == 6
    assert calc.invoke({"op": "multiply", "values": [2, 3, 4]})["value"] == 24


def test_calc_errors_do_not_raise():
    assert "division by zero" in calc.invoke({"op": "ratio", "values": [1, 0]})["error"]
    assert "division by zero" in calc.invoke({"op": "pct_change", "values": [0, 5]})["error"]
    assert "exactly 2" in calc.invoke({"op": "ratio", "values": [1]})["error"]
    assert "no values" in calc.invoke({"op": "sum", "values": []})["error"]


def test_registry_rules():
    registry = default_registry()
    assert registry.names() == ["calc", "market", "peers", "sql_metrics"]
    assert registry.get(["calc"])[0].name == "calc"
    with pytest.raises(KeyError):
        registry.get(["nope"])
    with pytest.raises(ValueError, match="already registered"):
        registry.register(calc)
    assert ToolRegistry().names() == []


def test_scripted_model_replays_text_and_tool_calls():
    model = scripted(tool_call("calc", {"op": "sum", "values": [1, 2]}), "The total is 3.").bind_tools([calc])
    first = model.invoke([HumanMessage("add 1 and 2")])
    assert first.tool_calls[0]["name"] == "calc"
    assert calc.invoke(first.tool_calls[0]["args"])["value"] == 3
    assert model.invoke([HumanMessage("done?")]).content == "The total is 3."
