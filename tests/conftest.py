import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SKILL = ROOT / "skills" / "hx-health"
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))


@pytest.fixture(scope="session")
def demo(tmp_path_factory):
    """The development case simulated once, and audited once, for the whole session."""
    from hx_health.cli import audit
    from hx_health.simulation import generate

    root = tmp_path_factory.mktemp("demo")
    generate(root / "data", seed=7)
    path, summary = audit(root / "data" / "historian.csv", SKILL / "references" / "demo-config.json", root / "audit")
    return {"root": root, "data": root / "data", "audit": root / "audit", "report": path, "summary": summary}
