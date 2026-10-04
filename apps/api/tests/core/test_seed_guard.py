from pathlib import Path
from types import SimpleNamespace

import pytest

SCRIPTS = Path(__file__).resolve().parents[4] / "scripts"


def test_the_demo_seed_refuses_to_run_in_production(monkeypatch):
    monkeypatch.syspath_prepend(str(SCRIPTS))
    import seed

    monkeypatch.setattr(seed, "get_settings", lambda: SimpleNamespace(environment="production"))
    with pytest.raises(SystemExit, match="production"):
        seed.main()
