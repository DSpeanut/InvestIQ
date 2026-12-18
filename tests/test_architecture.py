"""Enforces the layering rule from the README: core imports nobody; etl writes (imports core only);
agent and api read (import core, and api may import agent); nothing imports api."""
import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "investiq"
ALLOWED = {"core": set(), "etl": {"core"}, "agent": {"core"}, "api": {"core", "agent"}}


def imported_layers(path: Path) -> set[str]:
    layers = set()
    for node in ast.walk(ast.parse(path.read_text())):
        names = [node.module] if isinstance(node, ast.ImportFrom) and node.module else [a.name for a in getattr(node, "names", [])] if isinstance(node, ast.Import) else []
        for name in names:
            parts = name.split(".")
            if parts[0] == "investiq" and len(parts) > 1:
                layers.add(parts[1])
    return layers


def test_layers_only_import_what_they_may():
    bad = []
    for layer, allowed in ALLOWED.items():
        for path in (SRC / layer).rglob("*.py"):
            extra = imported_layers(path) - allowed - {layer}
            if extra:
                bad.append(f"{path.relative_to(SRC)} imports {sorted(extra)}")
    assert not bad, "\n".join(bad)


def test_no_leftover_old_package_name():
    assert not [p for p in SRC.rglob("*.py") if "stockanalyst." in p.read_text().replace("stockanalyst.duckdb", "")]
