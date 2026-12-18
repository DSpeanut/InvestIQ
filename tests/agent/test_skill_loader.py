import pytest

from investiq.agent.skills.loader import catalog_text, load_skills, parse_skill
from investiq.agent.tools.registry import default_registry

GOOD = """---
name: demo
description: Demo skill.
mode: fixed
tools: [calc]
steps:
  - calc
  - write
---
Body text.
"""


def test_real_skills_load_and_match_registry():
    skills = load_skills()
    assert set(skills) == {"company_snapshot", "general_qa"}
    assert skills["company_snapshot"].mode == "fixed" and skills["general_qa"].mode == "react"
    assert skills["company_snapshot"].step_tools() == ["sql_metrics", "market", "calc"]
    assert skills["general_qa"].max_steps == 6 and skills["general_qa"].body


def test_catalog_has_name_and_description_but_not_instructions():
    skills = load_skills()
    text = catalog_text(skills)
    assert "company_snapshot [fixed]" in text and "general_qa [react]" in text
    assert "Output template" not in text and "How to work" not in text


def test_parse_ok_and_version_changes_with_content():
    a = parse_skill(GOOD)
    b = parse_skill(GOOD.replace("Body text.", "Other text."))
    assert a.name == "demo" and a.body == "Body text." and a.version != b.version


@pytest.mark.parametrize("bad, msg", [
    (GOOD.replace("  - write\n", ""), "last step must be"),
    (GOOD.replace("tools: [calc]", "tools: []"), "not in its tools list"),
    (GOOD.replace("steps:\n  - calc\n  - write\n", ""), "needs steps"),
    (GOOD.replace("Demo skill.", "Use for: things"), "not valid YAML"),
    (GOOD.replace("mode: fixed", "mode: react"), "fixed mode only"),
    (GOOD.replace("mode: fixed", "mode: other"), "mode"),
    ("no header", "must start with"),
])
def test_bad_skills_are_rejected(bad, msg):
    with pytest.raises(Exception, match=msg):
        parse_skill(bad)


def test_name_must_match_folder():
    with pytest.raises(ValueError, match="does not match its folder"):
        parse_skill(GOOD, expected_name="other")


def test_registry_check_passes_for_the_real_skills_and_catches_a_missing_tool():
    registry = default_registry()
    registry.check_skills(load_skills())
    broken = parse_skill(GOOD.replace("tools: [calc]", "tools: [calc, nope]").replace("  - calc\n", "  - calc\n"))
    with pytest.raises(KeyError, match="nope"):
        registry.check_skills({"demo": broken})
