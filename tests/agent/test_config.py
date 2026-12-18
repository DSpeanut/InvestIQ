import pytest

from investiq.agent.config import AgentSettings, load_agent_settings


def test_defaults_when_section_missing(tmp_path):
    f = tmp_path / "s.yaml"; f.write_text("sec: {}\n")
    s = load_agent_settings(f)
    assert s.limits.max_stages == 3 and s.memory.compress_tokens == 6000 and s.mlflow.experiment == "investiq-agent"


def test_real_settings_file_loads_with_blank_models():
    s = load_agent_settings()
    assert set(s.models) == {"router", "skill", "synthesize", "guardrail", "compress"}
    with pytest.raises(ValueError, match="agent.models.router"):
        s.model_for("router")


def test_model_for_returns_configured_name():
    assert AgentSettings(models={"router": "x:y"}).model_for("router") == "x:y"
